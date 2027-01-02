"""The `sportstools bets` commands.

Each one returns the text to print, so the command line stays a thin layer: it prints
the text, or the error. Only `add --game`, `link`, `leg`, `close` and `check` read from the
odds provider, and only `close` and `check` cost credits. `check` judges a price before it is
bet, and is run by the command line itself (`cli.run_check_price`): it only reads the log.
"""

import argparse
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import Enum, auto
from itertools import groupby, permutations
from pathlib import Path

from pydantic import ValidationError

from sportstools.bets.bankroll import BankrollError, load_rules, standing
from sportstools.bets.checks import cannot_save
from sportstools.bets.closing import (
    CLOSING_WINDOW,
    MARKET_KEY,
    TWO_ON_ONE_GAME,
    WATCH_LEAD,
    Capture,
    Missed,
    PropRead,
    Target,
    at_its_number,
    by_game_kind,
    capturable,
    capture,
    complete,
    counted_by,
    due,
    leg_without_close,
    legs_to_match,
    next_due,
    no_prices_at,
    on_a_line,
    parlay_waiting,
    prop_reads,
    same_game,
    targets,
    unread_book,
)
from sportstools.bets.correction import (
    ONE_LINE,
    differences,
    has_close,
    one_line,
    without_stale_close,
)
from sportstools.bets.games import day_of, game_text, games_on, side_of, team_games, teams_of
from sportstools.bets.history import (
    Change,
    correction,
    earlier_rows,
    history_ids,
    history_path,
    kept,
    matching,
    naming,
    read_history,
    removal,
    removed_bets,
    resettlement,
)
from sportstools.bets.lock import changes_log, log_lock
from sportstools.bets.log import (
    BetLogError,
    find,
    merge,
    next_id,
    read_import,
    read_log,
    replace,
    version,
    write_log,
)
from sportstools.bets.models import (
    OVER_UNDER,
    RESULTS,
    TEAM_MARKETS,
    Bet,
    BetsError,
    Leg,
    entered,
    parse_moment,
)
from sportstools.bets.report import (
    bet_lines,
    by_game_count,
    count,
    leg_side,
    pick,
    render_bankroll,
    render_capture,
    render_list,
    render_report,
)
from sportstools.bets.steps import COMMANDS, Steps
from sportstools.bets.summary import render_summary, summarize, year_of
from sportstools.betting import with_game
from sportstools.config import Settings
from sportstools.odds.consensus import CONSENSUS_BOOKS, family
from sportstools.odds.models import (
    BOOK_NAMES,
    FEATURED_MARKETS,
    LOG_BOOKS,
    MONEYLINE,
    OWNER_BOOKS,
    Event,
    OddsError,
    OddsNotFoundError,
    OddsSource,
)
from sportstools.odds.names import name_key, plain_name, same_player
from sportstools.odds.the_odds_api import NFL, credit_cost
from sportstools.promos.plays import smart_play
from sportstools.promos.report import money, when
from sportstools.smart_bets.finder import SmartBet

# Opens the odds provider. It is called only by the commands that read from it.
OpenOdds = Callable[[], AbstractContextManager[OddsSource]]


class NoAnswer(Enum):
    """Why a question was given no answer."""

    # The input ended with nothing before it, where it is not a terminal: `< /dev/null`,
    # `ssh -n`, or Ctrl+D typed through `docker compose exec -T`, which cannot be told apart.
    ENDED = auto()
    # The input cannot be read at all, such as one closed or opened only for writing.
    UNREADABLE = auto()


# Asks the question shown and gives the answer typed, or why there is none.
Ask = Callable[[str], str | NoAnswer]

# Says a warning, which the command line prints on stderr after what the command says.
Warn = Callable[[str], None]

# The time now, read when a command starts and again when a question is answered.
Clock = Callable[[], datetime]

# No game is over this soon after its kickoff. A bet logged within it of being placed
# cannot be on a game that has ended and left the provider's list.
LOGGED_LATE = timedelta(minutes=90)
_SETTLED = tuple(result for result in RESULTS if result != "open")


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Add `bets` and its own commands to the command line's parser."""
    bets = commands.add_parser(
        "bets", help="log your bets, and see their return and closing-line value"
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--file",
        type=Path,
        metavar="FILE",
        help="the bet log (default: SPORTSTOOLS_BETS_FILE, or bets.csv)",
    )
    actions = bets.add_subparsers(dest="action", required=True, metavar="action")

    add = actions.add_parser("add", parents=[shared], help="log a bet you have placed")
    add.add_argument("--book", required=True, choices=LOG_BOOKS)
    game = add.add_mutually_exclusive_group(required=True)
    game.add_argument(
        "--game",
        metavar="TEAM",
        help="part of a team's name. The game is looked up at the odds provider, which is "
        "free, so the bet can be given a closing price later",
    )
    game.add_argument(
        "--event",
        metavar="TEXT",
        help='the game in your own words, such as "Cowboys at Chiefs", without a lookup',
    )
    add.add_argument(
        "--kickoff",
        metavar="WHEN",
        help="with --event: when the game starts, 2026-12-13T13:00, Eastern. With --game: "
        "the day of the game, 2026-12-13, which a bet logged after it was placed needs",
    )
    add.add_argument(
        "--market",
        required=True,
        help="h2h (moneyline), spreads, totals, alternate_spreads or alternate_totals for a "
        "spread or a total at another number than the main line, or any other name, such as "
        "parlay",
    )
    add.add_argument("--pick", required=True, help="the side: a team, over or under")
    add.add_argument(
        "--player",
        metavar="NAME",
        help='for a player prop: the player\'s full name, such as "Patrick Mahomes"',
    )
    add.add_argument("--point", type=float, help="the line: -6.5 for a spread, 44.5 for a total")
    add.add_argument(
        "--legs",
        type=int,
        metavar="COUNT",
        help="for a parlay: how many legs it has. Each is matched to its game with `bets leg`",
    )
    add.add_argument(
        "--odds",
        required=True,
        type=float,
        help="American odds as the book listed them, before any boost: -110 or +150",
    )
    add.add_argument(
        "--boost",
        type=float,
        metavar="PERCENT",
        help="a profit boost taken on the bet, in percent: 50 for a 50%% boost",
    )
    add.add_argument(
        "--boost-cap",
        type=float,
        metavar="DOLLARS",
        help="with --boost: the most the boost adds to a win, when the book caps it",
    )
    add.add_argument("--stake", required=True, type=float, help="the stake in dollars")
    add.add_argument("--bonus-bet", action="store_true", help="the stake was a bonus bet")
    add.add_argument("--placed", metavar="WHEN", help="when it was placed (default: now)")
    add.add_argument("--sport", default=NFL, help="the odds provider's name for the sport")
    add.add_argument("--note", default="", help="anything to remember about the bet")

    imported = actions.add_parser(
        "import", parents=[shared], help="add the bets in a CSV file to the log"
    )
    imported.add_argument("csv", type=Path, metavar="CSV", help="laid out like bets.example.csv")

    listing = actions.add_parser("list", parents=[shared], help="list the bets in the log")
    listing.add_argument("--open", action="store_true", help="only the bets still open")

    settle = actions.add_parser(
        "settle",
        parents=[shared],
        help="record how a bet ended, or change the result of a bet settled already",
    )
    settle.add_argument("id", type=int, help="the bet's number, from `bets list`")
    settle.add_argument("result", choices=_SETTLED)
    settle.add_argument(
        "--payout",
        type=float,
        metavar="DOLLARS",
        help="what the book paid back, stake included. A cash-out needs it; otherwise it "
        "is worked out from the odds and any profit boost, or kept as it was for a bet "
        "settled already that keeps its result",
    )
    settle.add_argument(
        "--on",
        metavar="WHEN",
        help="when it settled (default: now, or for a bet settled already, when it settled before)",
    )
    settle.add_argument(
        "--reason",
        metavar="TEXT",
        help='why a bet settled already is settled again, such as "picked the wrong '
        "result\", which it needs. Its earlier row is kept in the log's history with it",
    )

    named = actions.add_parser(
        "player",
        parents=[shared],
        help="name the player a prop is on, for one logged without --player, or another in "
        "place of one. Its earlier row is kept in the log's history beside it",
    )
    named.add_argument("id", type=int, help="the bet's number, from `bets list`")
    named.add_argument("name", help='the player\'s full name, such as "Patrick Mahomes"')
    named.add_argument(
        "--reason",
        metavar="TEXT",
        help='why another player is named, such as "typed it wrong", which a settled bet '
        "needs. It is kept with the earlier row",
    )

    for add_action in (_add_check, _add_edit, _add_remove, _add_matching):
        add_action(actions, shared)

    close = actions.add_parser(
        "close",
        parents=[shared],
        help="read the closing prices of open bets about to kick off, which costs credits",
    )
    close.add_argument(
        "--within",
        type=int,
        default=int(CLOSING_WINDOW.total_seconds() // 60),
        metavar="MINUTES",
        help="how soon a game must kick off for its price to be read (default: %(default)s)",
    )
    close.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again instead of reusing ones up to ten minutes old",
    )
    close.add_argument(
        "--watch",
        action="store_true",
        help="keep running, and read each open bet's closing price shortly before its game "
        "kicks off, once a game. Stop it with Ctrl+C",
    )
    close.add_argument(
        "--lead",
        type=int,
        default=int(WATCH_LEAD.total_seconds() // 60),
        metavar="MINUTES",
        help="with --watch, how long before kickoff each price is read (default: %(default)s)",
    )
    close.add_argument(
        "--props",
        action="store_true",
        help="read the player props and alternate lines too. They are read one game at a "
        "time, at up to a credit for each market read on the game: run without it first to "
        "see the cost",
    )

    actions.add_parser(
        "report",
        parents=[shared],
        help="the return on your bets, their closing-line value and what your bonus bets returned",
    )
    summary = actions.add_parser(
        "summary",
        parents=[shared],
        help="a year's winnings and losses, for tax records. It does not calculate tax",
    )
    summary.add_argument("--year", type=int, help="the year (default: the current one)")
    bankroll = actions.add_parser(
        "bankroll", parents=[shared], help="your bankroll rules, and the most they allow now"
    )
    bankroll.add_argument(
        "--rules",
        type=Path,
        metavar="FILE",
        help="the rules file (default: SPORTSTOOLS_BANKROLL_FILE, or bankroll.toml)",
    )


# What `bets edit --clear` leaves a bet with, by the name of the option it takes out. A
# boost taken out takes its cap with it, which caps nothing else.
_CLEARED: dict[str, dict[str, object]] = {
    "player": {"player": None},
    "point": {"point": None},
    "boost": {"boost": None, "boost_cap": None},
    "boost-cap": {"boost_cap": None},
    "note": {"notes": ""},
}


def _add_check(
    actions: argparse._SubParsersAction[argparse.ArgumentParser], shared: argparse.ArgumentParser
) -> None:
    """Add `bets check`, whose options are those of `bets add`, so that the bet checked can be
    logged by the same words."""
    check = actions.add_parser(
        "check",
        parents=[shared],
        help="say what a price in a sportsbook's app is worth by the other books' prices, and "
        "what to stake on it, before you place the bet. It logs nothing",
    )
    check.add_argument("--book", required=True, choices=LOG_BOOKS)
    _game_options(check, "the bet", "which picks another than the team's next one")
    check.add_argument(
        "--market",
        required=True,
        help="h2h (moneyline), spreads, totals, or a player prop by the odds provider's name for "
        "it, such as player_pass_yds. A line at another number than the main one is in the same "
        "market",
    )
    check.add_argument(
        "--pick",
        help="the side: a team, over, under, yes or no. A moneyline or a spread is on the team "
        "named with --game unless this names the other",
    )
    check.add_argument("--player", metavar="NAME", help="for a player prop: the player's name")
    # The line and the odds are read as text, so that a sign left out is asked for.
    check.add_argument(
        "--point", metavar="LINE", help="the line: -6.5 for a spread, 44.5 for a total"
    )
    check.add_argument(
        "--odds", required=True, help="American odds as the app shows them, sign and all: -110"
    )
    check.add_argument("--sport", default=NFL, help="the odds provider's name for the sport")
    check.add_argument(
        "--bankroll",
        type=float,
        metavar="DOLLARS",
        help="the money you have for betting now, for a stake in dollars when there are no "
        "bankroll rules. With rules, it can only lower their budget",
    )
    check.add_argument(
        "--max-stake",
        type=float,
        metavar="DOLLARS",
        help="the most to stake on one game. With bankroll rules, it can only lower theirs",
    )
    check.add_argument(
        "--cost",
        action="store_true",
        help="show what the check would cost in credits, and stop. It reads no prices",
    )
    check.add_argument(
        "--refresh",
        action="store_true",
        help="read the prices again, which costs credits, instead of reusing recent ones",
    )


def _add_edit(
    actions: argparse._SubParsersAction[argparse.ArgumentParser],
    shared: argparse.ArgumentParser,
) -> None:
    """`edit`, which corrects a detail of a bet typed wrong, keeping its earlier row in the
    history."""
    edit = actions.add_parser(
        "edit",
        parents=[shared],
        help="correct a bet's details, such as its odds or its stake. Its earlier row is kept in "
        "the log's history beside it",
        description="Correct a detail of a bet in the log, open or settled. Give what to change: "
        "the rest stays as it is. The game, the sport, the market and a parlay's legs cannot be "
        "changed: remove the bet and add it again.",
    )
    edit.add_argument("id", type=int, help="the bet's number, from `bets list`")
    edit.add_argument("--book", choices=LOG_BOOKS)
    edit.add_argument("--pick", help="the side: a team, over or under")
    edit.add_argument("--player", metavar="NAME", help="for a player prop: the player's full name")
    edit.add_argument("--point", type=float, help="the line: -6.5 for a spread, 44.5 for a total")
    edit.add_argument(
        "--odds",
        type=float,
        help="American odds as the book listed them, before any boost: -110 or +150",
    )
    edit.add_argument("--stake", type=float, help="the stake in dollars")
    edit.add_argument(
        "--bonus-bet",
        action=argparse.BooleanOptionalAction,
        help="whether the stake was a bonus bet",
    )
    edit.add_argument(
        "--boost", type=float, metavar="PERCENT", help="a profit boost taken on the bet, in percent"
    )
    edit.add_argument(
        "--boost-cap", type=float, metavar="DOLLARS", help="the most the boost adds to a win"
    )
    edit.add_argument("--placed", metavar="WHEN", help="when it was placed")
    edit.add_argument("--note", help="anything to remember about the bet")
    edit.add_argument(
        "--clear",
        action="append",
        choices=tuple(_CLEARED),
        default=[],
        help="take a detail out, such as a boost the bet did not have. It can be given again "
        "for another",
    )
    edit.add_argument(
        "--reason",
        metavar="TEXT",
        help='why it is corrected, such as "typed it wrong", which a settled bet needs. It is '
        "kept with the earlier row",
    )


def _add_remove(
    actions: argparse._SubParsersAction[argparse.ArgumentParser],
    shared: argparse.ArgumentParser,
) -> None:
    """`remove`, which removes a bet logged by mistake, keeping its row in the history."""
    removed = actions.add_parser(
        "remove",
        parents=[shared],
        help="remove a bet logged by mistake from the log. Its whole row is kept in the log's "
        "history beside it, with when and why",
    )
    removed.add_argument("id", type=int, help="the bet's number, from `bets list`")
    removed.add_argument(
        "--reason",
        required=True,
        metavar="TEXT",
        help='why it is removed, such as "logged twice", which is kept with it',
    )
    removed.add_argument(
        "--yes",
        action="store_true",
        help="remove it without showing it and asking first, such as where there is no input "
        "to answer from",
    )


def _add_matching(
    actions: argparse._SubParsersAction[argparse.ArgumentParser],
    shared: argparse.ArgumentParser,
) -> None:
    """`link` and `leg`, which match a bet or a parlay's leg to its game after it is logged."""
    link = actions.add_parser(
        "link",
        parents=[shared],
        help="match a bet logged with --event to its game, which is free, so it can get a "
        "closing price. Its earlier row is kept in the log's history beside it",
    )
    link.add_argument("id", type=int, help="the bet's number, from `bets list`")
    _game_options(link, "the bet")
    link.add_argument(
        "--pick", help="the side as the book names it, when the bet was logged in other words"
    )
    link.add_argument(
        "--player", metavar="NAME", help="for a player prop logged without it: the player"
    )
    link.add_argument(
        "--point", type=float, help="the line, for a spread or a total logged without it"
    )

    leg = actions.add_parser(
        "leg",
        parents=[shared],
        help="match one leg of a parlay to its game, which is free, so the parlay counts on "
        "that game and can get a closing price",
    )
    leg.add_argument("id", type=int, help="the parlay's number, from `bets list`")
    _game_options(leg, "the leg")
    leg.add_argument(
        "--market",
        required=True,
        help="h2h (moneyline), spreads, totals, alternate_spreads, alternate_totals or a prop",
    )
    leg.add_argument("--pick", required=True, help="the side: a team, over or under")
    leg.add_argument("--player", metavar="NAME", help="for a player prop: the player's full name")
    leg.add_argument("--point", type=float, help="the line: -6.5 for a spread, 44.5 for a total")
    leg.add_argument(
        "--sport",
        help="the odds provider's name for the leg's sport, when it is not the parlay's",
    )
    leg.add_argument(
        "--legs",
        type=int,
        metavar="COUNT",
        help="how many legs the parlay has, when it was logged without --legs",
    )


def _game_options(
    parser: argparse.ArgumentParser, what: str, day: str = "which a bet placed a while ago needs"
) -> None:
    parser.add_argument(
        "--game",
        required=True,
        metavar="TEAM",
        help=f"part of a team's name in the game {what} is on, looked up at the odds provider",
    )
    parser.add_argument(
        "--kickoff",
        metavar="DAY",
        help=f"the day of the game, 2026-12-13, {day}",
    )


def run(  # noqa: PLR0913 - `ask` and `warn` are how `bets remove` talks with the owner
    args: argparse.Namespace,
    settings: Settings,
    clock: Clock,
    odds: OpenOdds,
    *,
    ask: Ask,
    warn: Warn,
) -> str:
    """Run one `bets` command and return what it has to say. `ask` asks before `bets remove`
    removes a bet, and the clock is read again once it is answered. `warn` says what is
    wrong with how a command was run, though it went on."""
    path: Path = args.file or settings.bets_file
    now = clock()
    changes: dict[str, Callable[[], str]] = {
        "add": lambda: _add(args, path, settings, now, odds),
        "import": lambda: _import(args.csv, path),
        "settle": lambda: _settle(args, path, now),
        "player": lambda: name_player(
            path, args.id, args.name, now, fields=OPTIONS, reason=args.reason
        ),
        "edit": lambda: _edit(args, path, settings, now),
        "remove": lambda: _remove(args, path, clock, ask, warn),
        "close": lambda: _close(args, path, now, odds),
        "link": lambda: _link(args, path, now, odds),
        "leg": lambda: _leg(args, path, now, odds),
    }
    if args.action in changes:
        return changes[args.action]()
    return _show(args, path, settings, now)


def _show(args: argparse.Namespace, path: Path, settings: Settings, now: datetime) -> str:
    """The commands that only read the log: list, report, summary and bankroll."""
    if args.action == "bankroll":
        rules = load_rules(args.rules or settings.bankroll_file)
        return render_bankroll(standing(rules, read_log(path, missing_ok=True), now), now)
    bets = read_log(path)
    if args.action == "list":
        return render_list([bet for bet in bets if bet.is_open or not args.open], now)
    if args.action == "summary":
        return render_summary(summarize(bets, args.year or now.year), now)
    return render_report(bets, now)


@dataclass(frozen=True)
class When:
    """A moment of a bet that a refusal names: when it was placed, or when its game is.

    `name` is the field it is typed in: an option on the command line, which takes a day
    and a time together, or the day's box on a form with a box of its own for the time of
    day, `time`. The form joins the two, so a time with no day comes alone, and is refused
    for the day it lacks.
    """

    name: str
    time: str | None = None


@dataclass(frozen=True)
class Anyway:
    """How a bet at a book whose prices are not read is matched to its game all the same. It
    gets no closing price, but `exposure` or the stake limits of the smart bets can count it
    there. Each is a sentence of its own. `{id}` stands for the bet's number, and `{counted}`
    for what would count it, as `counted_by` says.
    """

    # Of a bet logged without its game. `{player}` asks for its player as `Fields.match_bet`
    # does.
    match_bet: str
    # Of a parlay with legs still to be matched.
    match_legs: str
    # Of an NFL prop matched to its game without its player, which `exposure` counts on him.
    name_player: str


@dataclass(frozen=True)
class Fields:
    """What a refusal asks the owner to change, and the line on a bet's closing price
    names, by the names of the fields they typed in.

    A refusal points to what can be changed where it is read. `OPTIONS` names the options
    of `bets add`, and the web app's form names its own boxes. `LINK` and `LEG` name the
    options of `bets link` and `bets leg`, which match a bet already in the log, with the
    more they ask for in `MatchFields`.
    """

    placed: When
    kickoff: When
    # Asks for the line, after the sentence saying that the bet needs one.
    line: str
    # Where the market is named, for a prop whose market is not the odds provider's key.
    market: str
    # What to look at again when no listed game has the team named. It follows "Check".
    check: str
    # When no listed game fits: how to log the bet without one, or what becomes of a bet
    # already logged. It follows "Check …, or" and "… is no longer listed:".
    unmatched: str
    # Of a bet placed once its game had kicked off: what becomes of it, and what to change
    # if it was placed before kickoff.
    after_kickoff: str
    # Of a bet logged a while after it was placed: confirm its game by the day of the game,
    # which `{day}` stands for, or what becomes of it otherwise.
    confirm_day: str
    # Of a bet logged without its game: how to match it, so it can get a closing price.
    # `{id}` stands for its number, and `{player}` asks for its player when it is a prop
    # logged without one.
    match_bet: str
    # Of a parlay logged without its legs: how to match them. `{id}` is its number.
    match_legs: str
    # Of a prop matched to its game without its player: how to name the player, so it can
    # get a closing price. `{id}` is its number.
    name_player: str
    # The same three for a bet at a book whose prices are not read.
    anyway: Anyway
    # Where each next step for a bet is taken: a command, or a button or form on the page.
    steps: Steps


@dataclass(frozen=True)
class MatchFields(Fields):
    """What a refusal of `bets link` or `bets leg` asks for beyond `Fields`, by the names of
    the fields the owner typed in: the command's options, or the boxes of the form under a
    bet on the web app's Bets page.
    """

    # Of a pick that names neither team: where to name one.
    side: str
    # Of a player prop leg without its player: where to name the player.
    player: str
    # Asks for the count of legs of a parlay logged without one. `{id}` is its number.
    legs: str
    # The markets a leg can be in, at every book: the ones a closing price can be read in. It
    # ends with the one asked for, `{market}`, which is none of them.
    leg_market: str


# The command line's own names, its options.
OPTIONS = Fields(
    placed=When("--placed"),
    kickoff=When("--kickoff"),
    line="Add --point, such as --point -6.5.",
    market="--market",
    check="the name",
    unmatched="log the bet with --event instead",
    after_kickoff=(
        "Log it with --event instead. If it was placed before kickoff, give that time with "
        "--placed and the day of the game with --kickoff."
    ),
    confirm_day="add --kickoff {day} to confirm it. If not, log it with --event instead.",
    match_bet=(
        "It will not get a closing price until it is matched to its game: "
        "`sportstools bets link {id} --game TEAM{player}`."
    ),
    match_legs=(
        "It can get a closing price once each leg is matched to its game with "
        f"`sportstools bets leg {{id}}`. {TWO_ON_ONE_GAME}"
    ),
    name_player=(
        "It will not get a closing price until its player is named: "
        "`sportstools bets player {id} NAME`, with the player's full name."
    ),
    anyway=Anyway(
        match_bet=(
            "Match it to its game all the same, so {counted} it there: "
            "`sportstools bets link {id} --game TEAM{player}`."
        ),
        match_legs=(
            "Match each leg to its game all the same with `sportstools bets leg {id}`, so "
            "{counted} all its games."
        ),
        name_player=(
            "Name its player all the same, so exposure counts it on the player: "
            "`sportstools bets player {id} NAME`, with the player's full name."
        ),
    ),
    steps=COMMANDS,
)

# The options `bets link` and `bets leg` both take.
_MATCHING = {
    "side": "Name one of the teams with --pick.",
    "player": "Add --player with the player's full name.",
    "legs": "say how many legs bet #{id} has with --legs, so it is known when all are in",
    "leg_market": (
        "--market for a leg is h2h, spreads, totals, alternate_spreads, alternate_totals or a "
        "player prop with --player, the markets that can get a closing price, and {market} is "
        "none of them"
    ),
}

# `bets link` matches a bet logged in the owner's own words, which stays so when no game
# fits. It takes the time the bet was placed from the log, which `bets edit` corrects.
LINK = MatchFields(
    placed=OPTIONS.placed,
    kickoff=OPTIONS.kickoff,
    line=OPTIONS.line,
    market=OPTIONS.market,
    check=OPTIONS.check,
    unmatched="the bet stays in your own words, without a closing price",
    after_kickoff=(
        "It stays in your own words, without a closing price. If it was placed before "
        "kickoff, correct its time with `sportstools bets edit` and link it again."
    ),
    confirm_day=(
        "add --kickoff {day} to confirm it. If not, it stays in your own words, without a "
        "closing price."
    ),
    match_bet=OPTIONS.match_bet,
    match_legs=OPTIONS.match_legs,
    name_player=OPTIONS.name_player,
    anyway=OPTIONS.anyway,
    steps=COMMANDS,
    **_MATCHING,
)

# `bets leg` matches one leg of a parlay in the log. A leg no game fits is not kept, and a
# parlay gets a closing price only once every leg is matched. A leg can be in another sport
# than its parlay, whose games are the ones looked through unless it names its own.
LEG = MatchFields(
    placed=OPTIONS.placed,
    kickoff=OPTIONS.kickoff,
    line=OPTIONS.line,
    market=OPTIONS.market,
    check="the name and --sport",
    unmatched="the leg goes unmatched, and the parlay gets no closing price",
    after_kickoff=(
        "The leg goes unmatched, and the parlay gets no closing price. If the parlay was "
        "placed before kickoff, correct its time with `sportstools bets edit` and match the "
        "leg again."
    ),
    confirm_day=(
        "add --kickoff {day} to confirm it. If not, the leg goes unmatched, and the parlay "
        "gets no closing price."
    ),
    match_bet=OPTIONS.match_bet,
    match_legs=OPTIONS.match_legs,
    name_player=OPTIONS.name_player,
    anyway=OPTIONS.anyway,
    steps=COMMANDS,
    **_MATCHING,
)


def find_game(  # noqa: PLR0913 - `fields` names the caller's fields in a refusal
    events: Sequence[Event],
    team: str,
    placed: datetime,
    now: datetime,
    *,
    fields: Fields,
    kickoff: datetime | None = None,
) -> Event:
    """The game a bet placed at `placed` on a team is on.

    The provider lists upcoming games and games in play, and drops a game once it ends.
    The team's first listed game is the one a bet placed just now is on. `kickoff` picks the
    team's game on its day instead, or the one that starts just then of two that day. A bet
    logged a while after it was placed may be on a game that has ended and is no longer
    listed, so it is matched only when `kickoff` confirms the game. A bet placed after the
    start has no closing price to read, and is not matched at all.
    """
    games = team_games(events, team, f"Check {fields.check}, or {fields.unmatched}.")
    if kickoff is not None:
        games = games_on(games, kickoff)
        if not games:
            raise BetLogError(
                f"no listed game with a team called {team} kicks off on "
                f"{day_of(kickoff).isoformat()}. A game that has ended is no longer listed: "
                f"{fields.unmatched}."
            )
    game = min(games, key=lambda event: event.kickoff)
    if game.started(placed):
        raise BetLogError(
            f"{game_text(game)} had kicked off when the bet was placed, so it is not "
            f"matched to a game. {fields.after_kickoff}"
        )
    if kickoff is None and now - placed > LOGGED_LATE:
        confirm = fields.confirm_day.format(day=day_of(game.kickoff).isoformat())
        raise BetLogError(
            "the bet was placed a while ago, and a game that has ended is no longer "
            f"listed. If it is on {game_text(game)}, {confirm}"
        )
    return game


def _logged_teams(bet: Bet) -> list[str]:
    """The teams of the game a bet in the log is matched to, from its name as `game_text`
    wrote it: none for a bet in the owner's own words, or an imported one whose game is
    named another way."""
    teams = [] if bet.event_id is None else bet.event.split(" at ")
    return teams if len(teams) == 2 else []  # noqa: PLR2004 - a game has two teams


def _moment(text: str, when: When) -> datetime:
    value = parse_moment(text)
    if isinstance(value, datetime):
        return value
    if when.time is not None and _time_of_day(text):
        raise BetLogError(f"{when.time} needs its day: fill in {when.name} too.")
    raise BetLogError(f"{when.name}: {text} is not a date or a time, such as 2026-12-13T13:00")


def _time_of_day(text: str) -> bool:
    """Whether `text` is a time of day alone, such as 20:15."""
    try:
        time.fromisoformat(text.strip())
    except ValueError:
        return False
    return ":" in text


def _new_bet(values: dict[str, object], *, odds_entered: bool = False) -> Bet:
    """The bet `values` make, checked. With `odds_entered`, its odds were typed in, and are
    held to the limit past which odds typed in are taken to be a typo (`LONGEST_ODDS`)."""
    try:
        return Bet.model_validate(values, context=entered("odds") if odds_entered else None)
    except ValidationError as error:
        raise BetLogError(cannot_save(error.errors())) from None


def _over_the_rules(bet: Bet, bets: Sequence[Bet], settings: Settings, now: datetime) -> str:
    """A line to add when a logged stake is more than the bankroll rules allowed."""
    if bet.bonus_bet:
        return ""
    try:
        rules = load_rules(settings.bankroll_file)
    except BankrollError:
        # Without rules there is nothing to hold the stake against.
        return ""
    cap = standing(rules, bets, now).cap(bet.stake)
    if cap.limited_by is None:
        return ""
    return (
        f"This stake is over your bankroll rules: {cap.limited_by} allowed "
        f"{money(cap.amount)}. It is logged all the same, because the log holds every bet."
    )


@dataclass(frozen=True)
class Logged:
    """A bet just added to the log, and what is said of it."""

    bet: Bet
    text: str


@dataclass(frozen=True)
class Placed:
    """A bet to log, as `bets add` takes it, from the command line or the web app.

    Each field is the option of the same name. Exactly one of `game` and `event` is
    given: `game` is part of a team's name, to look the game up at the odds provider, and
    `event` is the game in the owner's own words. The times are as typed, in Eastern time.
    """

    book: str
    market: str
    pick: str
    odds: float
    stake: float
    game: str | None = None
    event: str | None = None
    kickoff: str | None = None
    player: str | None = None
    point: float | None = None
    legs: int | None = None
    boost: float | None = None
    boost_cap: float | None = None
    bonus_bet: bool = False
    placed: str | None = None
    sport: str = NFL
    note: str = ""


def _add(
    args: argparse.Namespace, path: Path, settings: Settings, now: datetime, odds: OpenOdds
) -> str:
    placed = Placed(
        book=args.book,
        market=args.market,
        pick=args.pick,
        odds=args.odds,
        stake=args.stake,
        game=args.game,
        event=args.event,
        kickoff=args.kickoff,
        player=args.player,
        point=args.point,
        legs=args.legs,
        boost=args.boost,
        boost_cap=args.boost_cap,
        bonus_bet=args.bonus_bet,
        placed=args.placed,
        sport=args.sport,
        note=args.note,
    )
    return log_placed(placed, path, settings, now, odds, fields=OPTIONS).text


def log_placed(  # noqa: PLR0913 - `fields` names the caller's fields in a refusal
    placed: Placed,
    path: Path,
    settings: Settings,
    now: datetime,
    odds: OpenOdds,
    *,
    fields: Fields,
) -> Logged:
    """Log a bet the owner has placed, and say what was logged, as `bets add` does.

    With `game`, the game is looked up at the odds provider, which is free, so the bet
    can be given a closing price later. Only then is the provider opened. A refusal names
    the fields it asks for as `fields` does: the command line's options, or a form's boxes.
    """
    if (placed.game is None) == (placed.event is None):
        raise BetLogError(
            "give the game, as part of a team's name to look it up, or the event in your "
            "own words: one of them"
        )
    event: Event | None = None
    kickoff = _moment(placed.kickoff, fields.kickoff) if placed.kickoff else None
    moment = _moment(placed.placed, fields.placed) if placed.placed else now.replace(microsecond=0)
    if placed.game is not None:
        _check_line(placed.market, placed.pick, placed.player, placed.point, fields)
        with odds() as source:
            events = source.events(placed.sport)
            event = find_game(events, placed.game, moment, now, fields=fields, kickoff=kickoff)
    return add_bet(
        path,
        {
            "placed": moment,
            "book": placed.book,
            "sport": placed.sport,
            "event": game_text(event) if event else placed.event,
            "kickoff": event.kickoff if event else kickoff,
            "market": placed.market,
            "selection": side_of(placed.market, placed.pick, teams_of(event)),
            "player": placed.player,
            "point": placed.point,
            "odds": placed.odds,
            "boost": placed.boost,
            "boost_cap": placed.boost_cap,
            "stake": placed.stake,
            "bonus_bet": placed.bonus_bet,
            "event_id": event.event_id if event else None,
            "leg_count": placed.legs,
            "notes": placed.note,
        },
        settings,
        now,
        fields=fields,
    )


# The names of two players that only a suffix tells apart, where a bet is on one of them, by the
# game's id and the market's `family`, as `Play.namesakes` gives them.
Namesakes = Mapping[tuple[str, str], Collection[str]]


def logged_already(
    bets: Iterable[Bet], values: Mapping[str, object], namesakes: Namesakes | None = None
) -> Bet | None:
    """The bet in the log that is the one `values` describe: the same side of the same game,
    or a parlay of the same legs, at the same book with the same note.

    Its odds and its stake can differ, since the owner may give them another way the second
    time. So can when its games start, and whether the book shows its line as the main one or
    an alternate. A parlay in the log without all its legs, as one typed in is until they are
    matched, is known by its words and the day of its game. A bet without a note is for no
    promotion, so a bonus bet or a boosted one in the log is another bet, also when it was
    typed in without a note. None when the log has no such bet, and for values that make no
    bet.

    A player's name counts without its suffix, as one typed in may lack it. Only where
    `namesakes`, what the caller knows of the game's prices, has two players of that name is a
    bet on one not a bet on the other: see `_on_another_player`. With a bet on each in the log,
    the one whose name is this one with its suffix is given.
    """
    return next(iter(_each_logged(bets, values, namesakes or {})), None)


def _each_logged(
    bets: Iterable[Bet], values: Mapping[str, object], namesakes: Namesakes
) -> list[Bet]:
    """Every bet in the log that `logged_already` knows as the one `values` describe, those whose
    names are the same with their suffixes first."""
    try:
        wanted = _new_bet({"id": 1, **values})
    except BetLogError:
        return []
    side, words = _side_taken(wanted), _in_words(wanted)
    plain = not wanted.notes and not _with_a_promotion(wanted)
    found = []
    for bet in bets:
        if plain and _with_a_promotion(bet):
            continue
        same = _side_taken(bet) == side and not _on_another_player(bet, wanted, namesakes)
        if same or (_legs_missing(bet) and _in_words(bet) == words):
            found.append(bet)
    names = _names(wanted)
    return sorted(found, key=lambda bet: _names(bet) != names)


def with_blank_notes(bets: Sequence[Bet], changes: Iterable[Change]) -> list[Bet]:
    """The bets in the log, and after them each one that was there without a note before, by
    the log's history, without it again, for `logged_already`.

    So a bet logged for no promotion is still found once the owner has added a note to it. Any
    other earlier note is left out: a promotion's bet is known by the note it has now, which
    tells the bets of two promotions on one side apart.
    """
    had_none = {row.id for row in earlier_rows(changes) if not row.notes}
    return [
        *bets,
        *(bet.model_copy(update={"notes": ""}) for bet in bets if bet.notes and bet.id in had_none),
    ]


def on_same_side(
    bets: Iterable[Bet], values: Mapping[str, object], namesakes: Namesakes | None = None
) -> Bet | None:
    """An open bet in the log on the side `values` describe, at the same book, whatever
    its note and whether or not it is a bonus bet or has a boost: it may be the same bet typed
    in another way, or one placed for a promotion."""
    plain = {"notes": values["notes"], "bonus_bet": False, "boost": None, "boost_cap": None}
    still_open: dict[int, Bet] = {}
    for bet in bets:
        if bet.is_open:
            still_open.setdefault(bet.id, bet)
    found = logged_already(
        [bet.model_copy(update=plain) for bet in still_open.values()], values, namesakes
    )
    return None if found is None else still_open[found.id]


def _with_a_promotion(bet: Bet) -> bool:
    """Whether a bet is marked as placed with a promotion: a bonus bet, or one with a boost."""
    return bet.bonus_bet or bet.boost is not None


@dataclass(frozen=True)
class LoggedBets:
    """What one read of the bet log gives a list: its bets, or why it could not be read."""

    # The bets in the log, each once, to count the money on them. Empty when it could not be
    # read, and when there is no log yet.
    bets: Sequence[Bet] = ()
    # The bets to look for a listed one among: the same, and again without its note each that
    # had none before (`with_blank_notes`).
    known: Sequence[Bet] = ()
    # Why the log could not be read, in one line, for the list that goes on without it to say.
    # None when it was read, and when there is none yet.
    error: str | None = None
    # The same for the log's history, when the log itself was read. `known` then has each bet
    # only by the note it has now.
    history_error: str | None = None


def logged_bets(path: Path) -> LoggedBets:
    """The bets in the log at `path`, to say which of those a report lists are in it and to
    count the money on them. A log that cannot be read stops no list here, so each list says
    that it was made without it (`LoggedBets.error`), unless the bankroll rules, which read
    the log again, stop it first.

    A history that cannot be read stops no list either. It only tells that a bet had no note
    before, and every bet is still known by the note it has now and counted on its game. So
    only a bet whose note was added later can be missed (`history_missed`). The next bet
    logged, or changed with its earlier row kept, is refused with the reason.
    """
    try:
        bets = read_log(path, missing_ok=True)
    except BetLogError as error:
        return LoggedBets(error=_in_one_line(error))
    try:
        return LoggedBets(bets, with_blank_notes(bets, read_history(path)))
    except BetLogError as error:
        return LoggedBets(bets, bets, history_error=_in_one_line(error))


def _in_one_line(error: BetLogError) -> str:
    """What a refusal to read the log says, with its first problem alone and how many more
    there are: a file saved wrong can have one in every row."""
    what, *problems = str(error).splitlines()
    if not problems:
        return what
    more = len(problems) - 1
    others = f", and {more} more {'problem' if more == 1 else 'problems'}" if more else ""
    return f"{what} {problems[0].strip()}{others}"


def smart_bet_in(log: LoggedBets, bet: SmartBet, now: datetime) -> list[Bet]:
    """A bet the smart bets list, as it is in the owner's `log`: more than once when it was
    placed again. Empty when it is not there."""
    return _each_logged(log.known, smart_bet_values(bet, now), smart_play(bet).namesakes)


def history_missed(log: LoggedBets, listed: Iterable[SmartBet], now: datetime) -> str | None:
    """Why the history of the owner's `log` could not be read, when a smart bet `listed` as new
    is in the log but for its note: the history would say whether that note was added later.
    None when it was read, and when no bet listed needs it."""
    blank = [bet.model_copy(update={"notes": ""}) for bet in log.bets]
    missed = any(
        logged_already(blank, smart_bet_values(bet, now), smart_play(bet).namesakes) is not None
        for bet in listed
        if bet.logged is None
    )
    return log.history_error if missed else None


def smart_bet_values(bet: SmartBet, now: datetime) -> dict[str, object]:
    """A smart bet as the log's fields, to look for it there. Any stake will do: the log knows
    a bet whatever was staked on it, and the list may give this one none."""
    return {"placed": now, **smart_play(bet).logged_as(), "stake": 1.0}


def _legs_missing(bet: Bet) -> bool:
    """Whether a parlay's legs are not all matched to their games."""
    return bet.is_parlay and (bet.leg_count is None or len(bet.legs) < bet.leg_count)


def _in_words(bet: Bet) -> tuple[object, ...]:
    """What a parlay is on by its words alone, with the book it is at and its note.

    Its game is known by its day, since it can move to another time of the day after the
    parlay was typed in, and two teams meet once in a day.
    """
    day = None if bet.kickoff is None else day_of(bet.kickoff)
    return (bet.book, bet.is_parlay, bet.notes, bet.event, day, bet.selection)


def _side_taken(bet: Bet) -> tuple[object, ...]:
    """What a bet is on, by its game, its side and its line, or its legs' if it is a parlay,
    with the book it is at and its note.

    A game keeps its id when it moves to another time, which can change the order of a
    parlay's legs, so they count in any order.
    """
    return (bet.book, bet.is_parlay, bet.notes, *(_on(pick) for pick in _by_side(bet)))


def _by_side(bet: Bet) -> list[Bet | Leg]:
    """A single bet, or a parlay's legs in the order of their sides, so that two parlays of the
    same legs have them in the same order. Two legs that only a suffix in a name tells apart go
    by the whole name."""
    picks: Sequence[Bet | Leg] = bet.legs if bet.is_parlay else (bet,)
    return sorted(picks, key=lambda pick: (repr(_on(pick)), plain_name(pick.player or "")))


def _names(bet: Bet) -> list[str]:
    """The name of the player of a single bet, or of each leg of a parlay, with its suffix."""
    return [plain_name(pick.player or "") for pick in _by_side(bet)]


def _on_another_player(bet: Bet, wanted: Bet, namesakes: Namesakes) -> bool:
    """Whether a bet in the log is known to be on another player than `wanted`, the two being on
    one side by `_side_taken`, or a leg of the one on another than the same leg of the other.

    Legs on one side of one line, as on a father and on his son, are the other parlay's when
    some way of pairing them with its legs, one to one, has no pair on two players.
    """
    pairs = zip(_by_side(bet), _by_side(wanted), strict=True)
    for _, alike in groupby(pairs, key=lambda pair: _on(pair[1])):
        legs, others = zip(*alike, strict=True)
        if all(
            any(_two_players(*pair, namesakes) for pair in zip(legs, order, strict=True))
            for order in permutations(others)
        ):
            return True
    return False


def _two_players(logged: Bet | Leg, other: Bet | Leg, namesakes: Namesakes) -> bool:
    """Whether two bets or legs on one side by `_on` are known to be on two players.

    It is known when the game's prices list both, as a father and a son, and then each name is
    the player's it fits best (`same_player`). So "Pat Shooter" is the father, though it may have
    been typed in for the son: his bet can then be logged, where taking the one for the other
    would leave it out of the log with no way to add it from the page. A name that fits both
    alike, as "Pat Shooter" does a Jr. and a Sr., is not known to be another's.
    """
    listed = namesakes.get((other.event_id or "", family(other.market)), ())
    # Two books can each write one player's name their own way, and he is one all the same.
    names = {plain_name(name) for name in listed}
    his = same_player(logged.player or "", names)
    return bool(his) and set(his).isdisjoint(same_player(other.player or "", names))


def _on(pick: Bet | Leg) -> tuple[object, ...]:
    """What a single bet or a leg is on: its game, its market, its side, its player and its
    line.

    A prop's side and its player are kept as the owner typed them, so they count in any case,
    and the player with or without accents, stops and a suffix, as each book writes a name its
    own way.
    A line is the same bet in the main market and in the alternate one, which it moves between
    as the book moves its main line.
    """
    given = pick.player or ""
    # A name with no letter that the key keeps is known by itself.
    player = name_key(given) or given.casefold()
    return (pick.event_id, family(pick.market), pick.selection.casefold(), player, pick.point)


@changes_log
def add_bet(  # noqa: PLR0913 - `fields` names the caller's fields in the closing line
    path: Path,
    values: Mapping[str, object],
    settings: Settings,
    now: datetime,
    *,
    fields: Fields,
    once: str | None = None,
    namesakes: Namesakes | None = None,
) -> Logged:
    """Add a bet to the log, numbered after the last one, and say what was logged.

    `values` are the bet's fields but its number. Its odds are held to the limit past which
    odds typed in are taken to be a typo. A stake over the bankroll rules is logged all the
    same, with a line saying so. The line on its closing price names a field as `fields` does.

    With `once`, a bet in the log already (`logged_already`) is not added again, as when a
    button is pressed twice, and is refused in those words. `{id}` stands for the number of
    the one there and `{bet}` for the bet in a line. One logged without a note is still known
    once it has one (`with_blank_notes`). `namesakes` is as `logged_already` takes it.
    """
    bets = read_log(path, missing_ok=True)
    if once is not None:
        there = logged_already(with_blank_notes(bets, read_history(path)), values, namesakes)
        if there is not None:
            raise BetLogError(once.format(id=there.id, bet=pick(there)))
    bet = _new_bet({"id": next_id(bets, history_ids(path)), **values}, odds_entered=True)
    text = _said_of(bet, bets, settings, now, fields)
    write_log(path, [*bets, bet])
    return Logged(bet, text)


def _said_of(
    bet: Bet, before: Sequence[Bet], settings: Settings, now: datetime, fields: Fields
) -> str:
    """What is said of a bet logged at `now`, after the bets in the log `before` it."""
    game = bet.event if bet.kickoff is None else f"{bet.event}, {when(bet.kickoff, now.tzinfo)}"
    # A parlay looked up by a team is on that one game, so its kickoff counts here, which is
    # not so for one in your own words (`_kicked_off`).
    started = bet.event_id is not None and bet.kickoff is not None and bet.kickoff <= now
    closing = KICKED_OFF if started else _closing_hint(bet, None, now, fields)
    lines = [f"Logged bet #{bet.id}: {pick(bet)}", f"    {game}", closing]
    warning = _over_the_rules(bet, before, settings, now)
    return "\n".join([*lines, warning] if warning else lines)


def said_when_logged(  # noqa: PLR0913 - `fields` names the caller's fields in the closing line
    path: Path,
    bet_id: int,
    settings: Settings,
    logged: datetime,
    *,
    fields: Fields,
    same: Callable[[Bet], bool],
) -> str | None:
    """What was said of a bet when it was logged, at `logged`, for a form that is sent again.
    None when the log no longer has the bet, as once it was removed.

    `same` says whether a row is the bet as it was logged. A bet changed since is known by a
    row the log's history keeps of it. With no such row its number is another bet's, as after
    the log was restored from a backup, or a row was deleted by hand.

    It is worked out again from the log, so that no bet is kept anywhere else. A bet corrected
    since is given as it is now. One settled since is told of its closing price as it was then,
    while it was open. Its stake is held to the bankroll rules, and to the bets logged before
    it, as they are now, so the line on a stake over the rules can come or go.
    """
    bets = read_log(path, missing_ok=True)
    bet = next((bet for bet in bets if bet.id == bet_id), None)
    if bet is None:
        return None
    if not same(bet) and not any(
        row.id == bet_id and same(row) for row in earlier_rows(read_history(path))
    ):
        return None
    still_open = bet.model_copy(update={"result": "open", "payout": None, "settled": None})
    before = [other for other in bets if other.id < bet_id]
    return _said_of(still_open, before, settings, logged, fields)


def _edit(args: argparse.Namespace, path: Path, settings: Settings, now: datetime) -> str:
    """`bets edit`: correct what its options give, and leave the rest of the bet as it is."""
    options = {
        "book": args.book,
        "selection": args.pick,
        "player": args.player,
        "point": args.point,
        "odds": args.odds,
        "stake": args.stake,
        "bonus_bet": args.bonus_bet,
        "boost": args.boost,
        "boost_cap": args.boost_cap,
        "placed": args.placed,
        "notes": args.note,
    }
    given = {name: value for name, value in options.items() if value is not None}
    values: dict[str, object] = {}
    for option in args.clear:
        cleared = _CLEARED[option]
        if next(iter(cleared)) in given:
            raise BetLogError(f"give --{option} or --clear {option}, not both")
        values |= cleared
    values |= given
    if not values:
        raise BetLogError("give what to correct, such as --odds +150 or --stake 25")
    return correct_bet(path, args.id, values, settings, now, reason=args.reason, fields=OPTIONS)


@changes_log
def correct_bet(  # noqa: PLR0913 - `shown` and `fields` say where the bet was corrected
    path: Path,
    bet_id: int,
    values: Mapping[str, object],
    settings: Settings,
    now: datetime,
    *,
    fields: Fields,
    reason: str | None = None,
    shown: str | None = None,
) -> str:
    """Correct details of a bet in the log typed wrong, as `bets edit` does, and say what
    each is now and what it was.

    `values` are the details to change, by the bet's own names, with `placed` as typed. The
    rest stay as they are. The bet's row as it was goes to the log's history first, with
    when it was corrected and `reason`, which a settled bet needs: its profit is worked out
    again from what it now says. A bet that reads that way already is left as it is.

    A closing price read for another book, pick, line or player than the bet now has is
    cleared, since it was never this bet's, but a main spread's or total's stays through
    another line (`correction.same_side`). A bet matched to its game was placed before
    kickoff, so a time after it is refused.

    `shown` is the bet's version as a page showed it (`log.version`). A bet that changed
    since, such as by settling or by a closing price kept, is refused, so a page loaded
    before then cannot correct what it did not show.
    """
    bets = read_log(path)
    bet = _find(path, bets, bet_id, now)
    if shown is not None and version(bet) != shown:
        raise BetLogError(
            f"bet #{bet.id} changed after the page showed it, so it was not corrected. It now "
            "shows as it is: correct it again if it still needs it."
        )
    changed = _corrected(bet, values, fields)
    # As the log writes it: a figure typed with more digits than that changes nothing.
    if version(changed) == version(bet):
        return f"Bet #{bet.id} reads that way already, so nothing was changed: {pick(bet)}"
    _check_correction(bet, changed, now, fields)
    why = " ".join((reason or "").split())
    if not bet.is_open and not why:
        raise BetLogError(_no_reason_to_correct(bet, reason))
    if not _writable(why):
        raise BetLogError(
            f"the reason bet #{bet.id} is corrected has a character that cannot be written to "
            "the log's history, so the bet was left as it was. Type the reason again."
        )
    with kept(path, correction(bet, why, now)):
        write_log(path, replace(bets, changed))
    lines = [f"Corrected bet #{changed.id}: {pick(changed)}"]
    lines += [f"    {line}" for line in differences(bet, changed, now)]
    lines += _result_now(bet, changed, now)
    lines += _close_now(bet, changed, now, fields)
    if changed.is_open and changed.cash_staked > bet.cash_staked:
        others = [each for each in bets if each.id != bet.id]
        if warning := _over_the_rules(changed, others, settings, now):
            lines.append(warning)
    return "\n".join([*lines, _earlier_row(path, why)])


def _corrected(bet: Bet, values: Mapping[str, object], fields: Fields) -> Bet:
    """The bet with `values` in place of its own, checked as a bet typed in is, and without
    a closing price that was read for another side than it now has.

    Odds corrected are held to the limit past which odds typed in are taken to be a typo. A
    bet whose odds in the log are past it keeps them through a correction of anything else.
    """
    given = dict(values)
    if "placed" in given:
        typed = given["placed"]
        if not isinstance(typed, str) or not typed.strip():
            raise BetLogError(f"fill in {fields.placed.name}: a bet has the time it was placed")
        given["placed"] = _moment(typed, fields.placed)
    side = given.get("selection")
    if isinstance(side, str) and side.strip():
        given["selection"] = side_of(bet.market, side.strip(), _logged_teams(bet))
    odds_entered = given.get("odds", bet.odds) != bet.odds
    return without_stale_close(bet, _new_bet(bet.model_dump() | given, odds_entered=odds_entered))


def _check_correction(bet: Bet, changed: Bet, now: datetime, fields: Fields) -> None:
    """Refuse what a bet cannot be corrected to: a line in a market that has none, or a time
    placed that is still to come. A bet matched to its game cannot lose the line it needs or
    be placed once the game had kicked off, as one in the owner's own words can."""
    no_line = changed.is_parlay or changed.market == MONEYLINE
    if no_line and changed.point not in (None, bet.point):
        kind = "a parlay" if changed.is_parlay else "a moneyline"
        raise BetLogError(f"bet #{bet.id} is {kind}, which has no line of its own")
    # A bet logged without its line is not held to it when something else is corrected.
    had_none = bet.point is None and _needs_line(bet.market, bet.selection, bet.player)
    if changed.event_id is not None and not had_none:
        _check_line(changed.market, changed.selection, changed.player, changed.point, fields)
    if changed.placed == bet.placed:
        return
    # First, so a day typed wrong before a game is not taken for a bet placed in play.
    if changed.placed > now:
        raise BetLogError(
            f"bet #{bet.id} cannot have been placed at a time still to come, so it was left as "
            f"it was. Correct {fields.placed.name}."
        )
    picks = changed.legs if changed.is_parlay else (changed,)
    for each in picks:
        if each.event_id is None or each.kickoff is None or changed.placed < each.kickoff:
            continue
        raise BetLogError(
            f"{each.event} kicked off {when(each.kickoff, now.tzinfo, now)}, and a bet matched "
            f"to its game is placed before then, so bet #{bet.id} was left as it was. If it was "
            "placed in play, remove it and add it again with the game in your own words."
        )


def _no_reason_to_correct(bet: Bet, reason: str | None) -> str:
    """Why a settled bet is not corrected: the reason, which its earlier row is kept with,
    was not given, or was blank."""
    if reason is None:
        return (
            f"bet #{bet.id} has settled already, as {bet.result}. To correct it, run the "
            'command again with --reason, saying why, such as "typed it wrong". Its earlier '
            "row is kept in the log's history with the reason."
        )
    return (
        f"give the reason bet #{bet.id} is corrected, such as typed it wrong. It is kept with "
        "the bet's earlier row."
    )


def _result_now(bet: Bet, changed: Bet, now: datetime) -> list[str]:
    """What a correction made of a settled bet's result: what it won or lost, if that
    changed, when it counts from, if that moved, and that a payout given for it, such as a
    cash-out's, was not worked out again. Nothing for an open bet."""
    if changed.is_open:
        return []
    lines = []
    if _ended(changed) != _ended(bet):
        lines.append(f"    It {_ended(changed)}. Before, it {_ended(bet)}.")
    # A lost bet pays nothing, whatever it was for.
    payout = None if changed.result == "lost" else changed.payout
    if payout is not None and _terms(changed) != _terms(bet):
        lines.append(
            f"    The {money(payout)} the book paid back was given rather than worked out, so it "
            "stays. Settle the bet again to change it."
        )
    return lines + _moved(bet, changed, now)


def _terms(bet: Bet) -> tuple[float, float, bool, float | None, float | None]:
    """What a bet's payout is worked out from, beside its result."""
    return (bet.odds, bet.stake, bet.bonus_bet, bet.boost, bet.boost_cap)


def _close_now(bet: Bet, changed: Bet, now: datetime, fields: Fields) -> list[str]:
    """What a correction made of the bet's closing price: that it was cleared, for a price
    read for the bet as it was, and whether it can be read again, or that it was kept for a
    main spread's or total's line corrected, or taken out. For an open bet without one, how
    it can get one, if the correction is what lets it, or stops it, as moving it to or from a
    book whose prices are not read does."""
    cleared = has_close(bet) and not has_close(changed)
    if not cleared:
        # Only a main spread's or total's price is kept through another line.
        if has_close(changed) and changed.point != bet.point:
            return [_close_kept(changed)]
        before, after = ((capturable(each), unread_book(each)) for each in (bet, changed))
        if changed.is_open and after != before:
            return [_closing_hint(changed, None, now, fields)]
        return []
    if _legs_priced(bet):
        text = "Its legs' closing prices were cleared, since they were read at another book."
        if not changed.is_open:
            return [f"{text} They cannot be read again: the bet has settled."]
    else:
        text = "Its closing price was cleared, since it was read for the bet as it was."
    return [f"{text} {_read_again(changed, now, fields)}"]


def _close_kept(changed: Bet) -> str:
    """That a main spread's or total's closing price was kept through its line corrected, or
    taken out, and what the bet as corrected is compared with."""
    if changed.point is None:
        # Only a bet not matched to its game can lose its line, and without it the bet is
        # not compared with the close (`closing._line_missing`).
        return (
            f"Its closing price is kept, {ONE_LINE}, but the bet has no closing-line value "
            "until it has its line again."
        )
    if changed.closing_point is None:
        # Such as a price imported without its line: only the prices are compared
        # (`closing.line_gain`).
        return (
            f"Its closing price is kept, {ONE_LINE}, but it has no closing line to compare the "
            "line with, so only the prices are compared."
        )
    return f"Its closing price is kept, {ONE_LINE}: the line as corrected is compared with it."


def _legs_priced(bet: Bet) -> bool:
    """Whether a closing price was read for any leg of the bet. An imported parlay can have
    one of its own instead, which came with it."""
    return any(leg.closing_odds is not None for leg in bet.legs)


def _read_again(bet: Bet, now: datetime, fields: Fields) -> str:
    """Whether and how a closing price cleared by a correction can be read again."""
    if not bet.is_open:
        return "It cannot be read again: the bet has settled."
    if unread_book(bet):
        return f"None can be read again: {no_prices_at(bet)}."
    if any(leg.kickoff <= now for leg in bet.legs):
        return "The parlay gets no closing price: a leg's game has kicked off since."
    if complete(bet) and not same_game(bet):
        return _legs_close_step(bet, fields.steps)
    waiting = parlay_waiting(bet, now, steps=fields.steps)
    return waiting or _closing_hint(bet, None, now, fields)


# The books in the log whose prices are not read, where a bet gets no closing price.
_UNREAD = " or ".join(BOOK_NAMES[book] for book in LOG_BOOKS if book not in OWNER_BOOKS)


def close_at_stake(bet: Bet, now: datetime) -> str | None:
    """What correcting the bet would do to the closing price it has, for a page to say
    before it is corrected. None for a bet without one."""
    if not has_close(bet):
        return None
    line_kept = elsewhere = ""
    if bet.is_parlay:
        prices = "its legs' closing prices" if _legs_priced(bet) else "its closing price"
        text = f"Changing the book clears {prices}"
        game = "a leg's game"
        gone = any(leg.kickoff <= now for leg in bet.legs)
    else:
        text = "Changing the book, pick or line, or naming another player, clears its closing price"
        if one_line(bet.market):
            text = "Changing the book or pick clears its closing price"
            line_kept = f" Correcting the line keeps it, {ONE_LINE}."
        game = "the game"
        gone = _kicked_off(bet, None, now)
    if not bet.is_open:
        again = "cannot be read again: the bet has settled"
    elif gone:
        again = f"cannot be read again: {game} has kicked off"
    elif unread_book(bet):
        # An imported price. At another book one could be read, if the bet is matched.
        again = f"cannot be read again while the bet is at {BOOK_NAMES[bet.book]}"
    elif not targets(bet):
        # Such as an imported price, for a bet not matched to its game.
        again = "cannot be read again as the bet is logged"
    else:
        again = f"can be read again until {game} kicks off"
        elsewhere = f" A bet moved to {_UNREAD} gets none: no prices are read there."
    return f"{text}, which {again}.{elsewhere}{line_kept}"


def _earlier_row(path: Path, why: str) -> str:
    """Where the row of a bet just changed is kept as it was, and why it was changed, when
    a reason was given."""
    reason = f' and why: "{why}"' if why else ""
    return f"Its earlier row is kept in {history_path(path)}, with when it was changed{reason}."


def _check_line(
    market: str, side: str, player: str | None, point: float | None, fields: Fields
) -> None:
    """A spread, a total, main or alternate, or a player's over or under on a game needs
    its line.

    Without it, the closing price could be for another line altogether. A prop is on a
    player once it names one, or by its market's name, such as player_pass_yds, before
    `bets player` names the player.
    """
    if point is None and _needs_line(market, side, player):
        raise BetLogError(
            f"a spread, a total or an over or under on a player needs its line. {fields.line}"
        )


def _needs_line(market: str, side: str, player: str | None) -> bool:
    """Whether a pick has a line: a spread, a total, or a player's over or under."""
    on_a_player = player is not None or market.startswith("player_")
    return on_a_line(market) or (on_a_player and side.casefold() in OVER_UNDER)


def _prop_key(fields: Fields) -> str:
    """Why a prop whose market is not written as the odds provider's key gets no closing
    price, naming the market as `fields` does."""
    return (
        f"a player prop's {fields.market} is the odds provider's name for it, in lower case "
        "with underscores, such as player_pass_yds"
    )


def _check_leg_market(market: str, player: str | None, fields: MatchFields) -> None:
    """A leg is kept only if its close can be read: a parlay with a leg that never gets one
    would wait for it for good, and a leg cannot be taken out again."""
    if market in TEAM_MARKETS:
        return
    if player is not None:
        if not MARKET_KEY.fullmatch(market):
            raise BetLogError(_prop_key(fields))
        return
    if market.startswith("player_"):
        raise BetLogError(f"a player prop leg needs its player. {fields.player}")
    raise BetLogError(fields.leg_market.format(market=market))


# Of a bet whose game had kicked off when it was logged or matched.
KICKED_OFF = "It will not get a closing price: the game has kicked off."


def _closing_hint(bet: Bet, event: Event | None, now: datetime, fields: Fields) -> str:
    """Whether and how the bet can be given a closing price, for the owner to read. A field
    it names is named as `fields` does: the command line's options, or a form's boxes."""
    if _kicked_off(bet, event, now):
        return KICKED_OFF
    if unread_book(bet):
        close = f"It will not get a closing price: {no_prices_at(bet)}."
        if has_close(bet):
            # Imported with the bet, which `_read_again` has not cleared.
            close = f"It keeps the closing price it came with, and {no_prices_at(bet)}."
        return " ".join([close, *_anyway(bet, now, fields)])
    if bet.is_parlay:
        return _parlay_hint(bet, now, fields)
    if capturable(bet):
        return _close_step(bet, fields.steps)
    return _no_close_yet(bet, fields)


def _parlay_hint(bet: Bet, now: datetime, fields: Fields) -> str:
    """Whether and how a parlay can be given a closing price, from its legs' own."""
    if same_game(bet) or leg_without_close(bet):
        return f"It will not get a closing price. {parlay_waiting(bet, steps=fields.steps)}"
    if not complete(bet):
        return fields.match_legs.format(id=bet.id)
    # A leg's game can have started unread, such as while the bet was logged at Fanatics.
    missed = None if targets(bet, now) else parlay_waiting(bet, now, steps=fields.steps)
    return missed or _legs_close_step(bet, fields.steps)


def _anyway(bet: Bet, now: datetime, fields: Fields) -> list[str]:
    """What is still to be matched of a bet at a book whose prices are not read, and how.
    Empty when nothing is, or when nothing would count the bet for it."""
    counted = counted_by(bet)
    if counted is not None and to_match(bet, now) is not None:
        if bet.is_parlay:
            return [fields.anyway.match_legs.format(id=bet.id, counted=counted)]
        player = _player_option(bet)
        return [fields.anyway.match_bet.format(id=bet.id, counted=counted, player=player)]
    if bet.sport == NFL and player_to_name(bet, now):
        return [fields.anyway.name_player.format(id=bet.id)]
    return []


def _player_option(bet: Bet) -> str:
    """What `bets link` needs for a prop logged without its player, after the rest of the
    command. Empty for any other bet."""
    return " --player NAME" if bet.player is None and _on_a_player(bet) else ""


def _on_a_player(bet: Bet) -> bool:
    """Whether a bet is on a player: it names one, or its market is a player prop's."""
    return bet.player is not None or bet.market.startswith("player_")


def _legs_close_step(bet: Bet, steps: Steps) -> str:
    """How a parlay whose every leg is matched to a game of its own gets its closing price:
    from its legs' own, each read before its game kicks off."""
    by_game = any(target.by_game for target in targets(bet))
    step = steps.close_props if by_game else steps.close
    return f"{step} within an hour of each leg's kickoff to read its closing price."


def _close_step(bet: Bet, steps: Steps) -> str:
    """How a bet that can get a closing price gets it: with the read of every game of its
    sport, or with the props and alternate lines, read one game at a time."""
    if bet.market in FEATURED_MARKETS:
        return f"{steps.close} within an hour of kickoff to read its closing price."
    if at_its_number(bet.market):
        most = sum(credit_cost(read.markets, CONSENSUS_BOOKS) for read in prop_reads([Target(bet)]))
        whose = "game" if bet.player is None else "player"
        return (
            f"{steps.close_props} within an hour of kickoff to read its closing price. An "
            f"alternate line is read one game at a time, with the {whose}'s main line, at up to "
            f"{count(most, 'credit')} for the game."
        )
    return (
        f"{steps.close_props} within an hour of kickoff to read its closing price. "
        "A prop is read one game at a time, at up to a credit for each prop market on the "
        "game."
    )


def _kicked_off(bet: Bet, event: Event | None, now: datetime) -> bool:
    """Whether a bet's game has kicked off, so no close is left to read for it: the game
    looked up, or the one a bet in your own words gives. A bet in your own words whose game
    has kicked off is not offered a match either (`to_match`). A parlay's own kickoff is
    not its legs', which are matched one at a time.
    """
    if event is not None:
        return event.started(now)
    return not bet.is_parlay and bet.kickoff is not None and bet.kickoff <= now


def _no_close_yet(bet: Bet, fields: Fields) -> str:
    """Why a bet that is not a parlay cannot be given a closing price as it is logged."""
    if bet.player is not None and not MARKET_KEY.fullmatch(bet.market):
        return f"It will not get a closing price: {_prop_key(fields)}."
    on_a_player = _on_a_player(bet)
    if bet.event_id is None and (bet.market in TEAM_MARKETS or on_a_player):
        return fields.match_bet.format(id=bet.id, player=_player_option(bet))
    if bet.event_id is not None and on_a_player and bet.player is None:
        # The bet is matched to its game, so `bets link` refuses it: `bets player` names
        # the player, or the form under the bet on the page.
        return f"{fields.name_player.format(id=bet.id)}{_side_to_correct(bet, fields.steps)}"
    return (
        "It will not get a closing price: that needs a moneyline, a spread, a total, an "
        "alternate line or a player prop, on a game and with its line, or a parlay whose legs "
        "are matched."
    )


def _side_to_correct(bet: Bet, steps: Steps) -> str:
    """For a prop whose pick may not be the book's name for its side, how to correct it.

    An over or an under is one. Any other pick is read as the side's name.
    """
    if bet.selection.casefold() in OVER_UNDER:
        return ""
    line = "" if bet.point is not None else ", and give an over or under its line"
    return (
        f" If its pick, {bet.selection}, is not the side as the book names it, such as over "
        f"or under, correct it with {steps.correct}{line}."
    )


def _import(source: Path, path: Path) -> str:
    with log_lock(path):
        changes = read_history(path)
        result = merge(
            read_log(path, missing_ok=True),
            read_import(source),
            retired=[change.bet.id for change in changes],
            removed=removed_bets(changes),
            earlier=earlier_rows(changes),
        )
        if result.added:
            write_log(path, result.bets)
    text = f"Added {count(len(result.added), 'bet')} from {source} to {path}."
    if result.duplicates:
        text += f" Left out {count(result.duplicates, 'bet')} already in the log."
    if result.removed:
        text += (
            f" Left out {count(result.removed, 'bet')} removed from the log before, kept in "
            f"{history_path(path)}."
        )
    return text


def _settle(args: argparse.Namespace, path: Path, now: datetime) -> str:
    return settle_bet(
        path, args.id, args.result, now, payout=args.payout, on=args.on, reason=args.reason
    )


@changes_log
def settle_bet(  # noqa: PLR0913 - each is one of `bets settle`'s options, by name
    path: Path,
    bet_id: int,
    result: str,
    now: datetime,
    *,
    payout: float | None = None,
    on: str | None = None,
    reason: str | None = None,
    shown: str | None = None,
) -> str:
    """Record how a bet ended, and say what it won or lost, as `bets settle` does.

    `on` is when it settled, as typed. Left out, it is now for an open bet, and for a bet
    settled already when it settled before, so a result changed later counts in the same
    year as the one it replaces. The answer for an open bet says when it counts from, and
    how to move it when `on` was left out and its game started in an earlier year.

    `payout` left out is worked out from the odds, except for a settled bet left with the
    result it has, which keeps what it was paid, such as a dead heat's, as the page sends
    it: changing only when it settled changes only that.

    A settled bet is settled again to change its result, its settle date or its payout,
    which needs `reason`, and an open bet is refused one. The settled bet's row as it was
    goes to the log's history first, with when it was changed and the reason, so the log
    and its history still keep every result it had. A bet settled again just as it was is
    left as it is.

    `shown` is the bet's version as a page showed it (`log.version`). A bet that changed
    since, such as by settling elsewhere or by a closing price kept, is refused, so a page
    loaded before then cannot settle what it did not show.
    """
    bets = read_log(path)
    bet = _find(path, bets, bet_id, now)
    if shown is not None and version(bet) != shown:
        if bet.is_open:
            raise BetLogError(
                f"bet #{bet.id} changed after the page showed it, so it was left open. It "
                "now shows as it is: pick its result again to settle it."
            )
        raise BetLogError(
            f"bet #{bet.id} changed after the page showed it, so its result was left as it "
            "was. It now shows as it is: pick its result again if it should still change."
        )
    why = None if reason is None else " ".join(reason.split())
    if bet.is_open and why:
        raise BetLogError(
            f"bet #{bet.id} is still open, so it has no result to change: settle it without "
            "a reason."
        )
    settled: datetime | None
    if on:
        settled = _moment(on, When("--on"))
    else:
        settled = now.replace(microsecond=0) if bet.is_open else bet.settled
    if payout is None and result == bet.result:
        payout = bet.payout
    values = bet.model_dump() | {"result": result, "payout": payout, "settled": settled}
    changed = _new_bet(values)
    if bet.is_open:
        write_log(path, replace(bets, changed))
        return "\n".join(
            [
                f"Settled bet #{changed.id} as {result}: {pick(changed)}",
                f"    It {_ended(changed)}.",
                *_counted(changed, now, dated=bool(on)),
            ]
        )
    if version(changed) == version(bet):
        return f"Bet #{bet.id} has settled as {bet.result} already: {pick(bet)}"
    what = _what_changes(bet, changed)
    if not why:
        raise BetLogError(_no_reason(bet, why, what))
    if not _writable(why):
        raise BetLogError(
            f"the reason bet #{bet.id}'s {what} {_is(what)} changed has a character that "
            "cannot be written to the log's history, so the bet was left as it was. Type the "
            "reason again."
        )
    with kept(path, resettlement(bet, why, now)):
        write_log(path, replace(bets, changed))
    instead = "" if changed.result == bet.result else f", in place of {bet.result}"
    return "\n".join(
        [
            f"Settled bet #{changed.id} again as {result}{instead}: {pick(changed)}",
            f"    It {_ended(changed)}. Before, it {_ended(bet)}.",
            *_moved(bet, changed, now),
            _earlier_row(path, why),
        ]
    )


def _ended(bet: Bet) -> str:
    """What a settled bet won or lost: "won $18.00", "lost $10.00" or "broke even"."""
    profit = bet.profit or 0.0
    if profit == 0:
        return "broke even"
    return f"{'won' if profit > 0 else 'lost'} {money(abs(profit))}"


def _what_changes(bet: Bet, changed: Bet) -> str:
    """What settling a bet again changes: its "result", or else its "settle date", its
    "payout", or its "settle date and payout"."""
    if changed.result != bet.result:
        return "result"
    parts = [
        name
        for name, differs in (
            ("settle date", changed.settled != bet.settled),
            ("payout", changed.payout != bet.payout),
        )
        if differs
    ]
    return " and ".join(parts)


def _is(what: str) -> str:
    """The verb for what `_what_changes` names: "are" for two things, else "is"."""
    return "are" if " and " in what else "is"


def _counted(bet: Bet, now: datetime, *, dated: bool) -> list[str]:
    """When a bet just settled counts from, and the year's summary it is in, as lines of the
    answer, as the owner chose on 2027-01-01.

    The log does not know when the book settled the bet. So when the date was left out and
    the bet's game started in an earlier year, such as one played on December 31 and settled
    the morning after, a second line says how to move it. `dated` is whether `--on` gave the
    date, which is then taken as meant.

    A parlay goes by the last of the games the log has for it, since it cannot settle as won
    before that one ends.
    """
    year = year_of(bet)
    lines = [f"    It counts from {when(bet.counted_on, now.tzinfo, now)}, in {year}'s summary."]
    kickoffs = [leg.kickoff for leg in bet.legs]
    if bet.kickoff is not None:
        kickoffs.append(bet.kickoff)
    if dated or not kickoffs:
        return lines
    day = day_of(max(kickoffs))
    if day.year < year:
        # A parlay can have legs not matched to a game yet, so only the log's are spoken for.
        started = "The last of its games in the log" if bet.is_parlay else "Its game"
        lines.append(
            f"    {started} started in {day.year}. If the book settled the bet that year too, "
            f"move it there with `sportstools bets settle {bet.id} {bet.result} --on "
            f'{day.isoformat()} --reason "settled in {day.year}"`.'
        )
    return lines


def _moved(bet: Bet, changed: Bet, now: datetime) -> list[str]:
    """When a settled bet counts from once it is changed, as a line of the answer, if that
    moved, and the year's summary it moved to, if it left one year for another: nothing if
    it stayed."""
    zone = now.tzinfo
    was, is_now = (when(each.counted_on, zone, now) for each in (bet, changed))
    # The minute is as near as it is said, so a time placed corrected by seconds stays.
    if is_now == was:
        return []
    line = f"    It counts from {is_now}, in place of {was}"
    before, after = year_of(bet), year_of(changed)
    if before != after:
        line += f", so in {after}'s summary, not {before}'s"
    return [f"{line}."]


def _no_reason(bet: Bet, why: str | None, what: str) -> str:
    """Why a settled bet is not settled again: the reason, which its earlier row is kept
    with, was not given, or was blank. `what` is what it would change (`_what_changes`)."""
    example = "picked the wrong result" if what == "result" else "typed it wrong"
    if why is None:
        return (
            f"bet #{bet.id} has settled already, as {bet.result}. To change its {what}, run "
            f'the command again with --reason, saying why, such as "{example}". Its earlier '
            "row is kept in the log's history with the reason."
        )
    return (
        f"give the reason bet #{bet.id}'s {what} {_is(what)} changed, such as {example}. It "
        "is kept with the bet's earlier row."
    )


@changes_log
def name_player(  # noqa: PLR0913 - `fields` names the caller's steps in its answer
    path: Path,
    bet_id: int,
    name: str,
    now: datetime,
    *,
    fields: Fields,
    reason: str | None = None,
    unnamed_only: bool = False,
) -> str:
    """Name the player of a prop in the log, and say so, as `bets player` does: one logged
    without its player, or before the `player` column.

    An open bet is then told whether it can get a closing price, with each field and step
    named as `fields` names them: the command line's, or the web app's.

    The bet's row as it was goes to the log's history first, so an import still knows the
    bet by it, with `reason` when one is given.

    The command line can name the player of any prop, settled or not, and name another in
    place of one. That corrects the bet, as `correct_bet` does: a closing price read for the
    other player is cleared, and a settled bet needs `reason`, as the owner chose on
    2026-12-23. Naming the player of one logged without him replaces nothing, so it needs
    none.
    `unnamed_only` refuses all but a bet the page offers its form for
    (`player_to_name`), for a page that may have been loaded before the bet settled or its
    player was named.
    """
    bets = read_log(path)
    bet = _open_bet(path, bets, bet_id, now) if unnamed_only else _find(path, bets, bet_id, now)
    if unnamed_only and bet.player is not None:
        raise BetLogError(
            f"bet #{bet.id} names its player already: {bet.player}. To change it, use "
            f"{fields.steps.correct}."
        )
    changed = _new_bet(bet.model_dump() | {"player": name})
    if unnamed_only and not player_to_name(bet, now):
        raise BetLogError(_no_player_to_name(bet))
    if changed.player == bet.player:
        return f"Bet #{bet.id} is already on {bet.player}: {pick(bet)}"
    why = " ".join((reason or "").split())
    if bet.player is not None and not bet.is_open and not why:
        raise BetLogError(_no_reason_to_correct(bet, reason))
    if not _writable(why):
        raise BetLogError(
            f"the reason given for bet #{bet.id} has a character that cannot be written to the "
            "log's history, so the bet was left as it was. Type the reason again."
        )
    named = f"Bet #{changed.id} is now on {changed.player}"
    if bet.player is None:
        with kept(path, naming(bet, now, why)):
            write_log(path, replace(bets, changed))
        lines = [f"{named}: {pick(changed)}"]
        if changed.is_open:
            lines.append(_closing_hint(changed, None, now, fields))
        return "\n".join([*lines, _earlier_row(path, why)])
    changed = without_stale_close(bet, changed)
    with kept(path, correction(bet, why, now)):
        write_log(path, replace(bets, changed))
    closing = _close_now(bet, changed, now, fields)
    if not closing and changed.is_open and not has_close(changed):
        closing = [_closing_hint(changed, None, now, fields)]
    lines = [f"{named} in place of {bet.player}: {pick(changed)}", *closing]
    return "\n".join([*lines, _earlier_row(path, why)])


def _remove(args: argparse.Namespace, path: Path, clock: Clock, ask: Ask, warn: Warn) -> str:
    """`bets remove`: show the bet and ask before removing it, unless `--yes` says not to.

    Only yes removes it. Any other answer means no, as Ctrl+C and Ctrl+D at a terminal do.
    Off a terminal, the input's end with nothing before it, as with `< /dev/null` or
    `ssh -n`, removes nothing either. It is not an error, since Ctrl+D typed through
    `docker compose exec -T` arrives just as it does, but the command was not run as it
    should be, so a warning says to add `--yes` to remove the bet without the question. An
    input that cannot be read at all, such as one closed or opened only for writing, is an
    error that says the same. A blank reason, a number the log does not hold and a history
    that cannot be read are each refused before the question, rather than once it is
    answered. A bet removed elsewhere while the question waited is said to be, whatever the
    answer, in place of saying it is still in the log or how to remove it.

    The log is not held while the question waits for an answer, since the web service and
    the watches change it too. So the bet is removed only if it is still as it was shown, and
    its history keeps when the answer came, not when the question was asked.
    """
    now = clock()
    if args.yes:
        return remove_bet(path, args.id, args.reason, now)
    why = _reason(args.id, args.reason)
    bet = _find(path, read_log(path), args.id, now)
    read_history(path)
    question = [
        "This bet would be removed from the log:",
        *bet_lines(bet, now, steps=None),
        f'Remove bet #{bet.id}, because "{why}"? [y/N] ',
    ]
    answer = ask("\n".join(question))
    if answer is NoAnswer.UNREADABLE:
        raise BetsError(
            f"the input cannot be read, so bet #{bet.id} was not removed. Add --yes to remove "
            "it without the question."
        )
    if answer is not NoAnswer.ENDED and answer.strip().lower() in {"y", "yes"}:
        return remove_bet(path, bet.id, why, clock(), shown=version(bet), asked=True)
    gone = _removed_meanwhile(path, bet.id, clock())
    if gone is not None:
        return gone
    if answer is NoAnswer.ENDED:
        warn(
            f"the input ended with no answer. Add --yes to remove bet #{bet.id} without the "
            "question."
        )
    return f"Nothing was removed: bet #{bet.id} is still in the log."


def _removed_meanwhile(path: Path, bet_id: int, now: datetime) -> str | None:
    """What to say when the bet numbered `bet_id`, shown with the question, was removed
    elsewhere, as from the web app, while the question waited for an answer that did not
    remove it: None while the log still holds it, or when the log cannot be read. Saying it
    is still in the log, or how to remove it, would then be untrue."""
    try:
        bets = read_log(path)
    except BetsError:
        return None
    if any(bet.id == bet_id for bet in bets):
        return None
    gone = _last_removal(path, bet_id)
    if gone is None:
        return f"Nothing was removed here: bet #{bet_id} left the log while the question waited."
    why = f': "{gone.reason}"' if gone.reason else ""
    return (
        f"Nothing was removed here: bet #{bet_id} was removed from the log while the question "
        f"waited, on {when(gone.changed, now.tzinfo, now)}{why}."
    )


def _reason(bet_id: int, reason: str) -> str:
    """The reason a bet is removed, with its spaces made single: refused when blank, or when
    it cannot be written to the history."""
    why = " ".join(reason.split())
    if not why:
        raise BetLogError(
            f"give the reason bet #{bet_id} is removed, such as logged twice. It is kept with "
            "the bet's row."
        )
    if not _writable(why):
        raise BetLogError(
            f"the reason bet #{bet_id} is removed has a character that cannot be written to "
            "the log's history, so it was not removed. Type the reason again."
        )
    return why


@changes_log
def remove_bet(  # noqa: PLR0913 - `shown` and `asked` say where the bet was shown
    path: Path,
    bet_id: int,
    reason: str,
    now: datetime,
    *,
    shown: str | None = None,
    asked: bool = False,
) -> str:
    """Remove a bet from the log, as `bets remove` does, and say what was removed and where
    it is kept.

    Any bet can be removed, open or settled. Its whole row goes to the log's history first,
    with when it was removed and `reason`, so the log and its history still keep every bet
    in full, and its number is never given to another bet.

    `shown` is the bet's version as a page showed it (`log.version`), or as `bets remove`
    showed it in its question when `asked`. A bet that changed since, such as by settling or
    by a closing price kept, is refused, so what was not shown is never removed.
    """
    why = _reason(bet_id, reason)
    bets = read_log(path)
    bet = _find(path, bets, bet_id, now)
    if shown is not None and version(bet) != shown:
        if asked:
            raise BetLogError(
                f"bet #{bet.id} changed while the question waited for an answer, so it was not "
                "removed. Run bets remove again to see it as it is now."
            )
        raise BetLogError(
            f"bet #{bet.id} changed after the page showed it, so it was not removed. It now "
            "shows as it is: remove it again if it should still go."
        )
    # `kept` writes the history before the log, so a removal stopped between the two keeps
    # the bet's row rather than losing it.
    with kept(path, removal(bet, why, now)):
        write_log(path, [each for each in bets if each.id != bet.id])
    lines = [f"Removed bet #{bet.id} from the log:", *bet_lines(bet, now, steps=None)]
    if not bet.is_open:
        lines.append(f"It no longer counts in the report or in {year_of(bet)}'s summary.")
    lines.append(
        f'Its whole row is kept in {history_path(path)}, with when it was removed and why: "{why}".'
    )
    return "\n".join(lines)


def _writable(text: str) -> bool:
    """Whether the text can be written to a file, as UTF-8: not with half of a pair of
    characters, which a hand-made request can send."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _find(path: Path, bets: Sequence[Bet], bet_id: int, now: datetime) -> Bet:
    """The bet numbered `bet_id` in the log at `path`. A number the log does not hold is
    refused, saying when and why the bet was removed when its history keeps it."""
    try:
        return find(bets, bet_id)
    except BetLogError:
        gone = _last_removal(path, bet_id)
        if gone is None:
            raise
        why = f': "{gone.reason}"' if gone.reason else ""
        raise BetLogError(
            f"bet #{bet_id} was removed from the log on {when(gone.changed, now.tzinfo, now)}"
            f"{why}. Its whole row is kept in {history_path(path)}."
        ) from None


def _last_removal(path: Path, bet_id: int) -> Change | None:
    """When and why the bet numbered `bet_id` was last removed from the log at `path`: None
    if it never was, or the history cannot be read."""
    try:
        changes = read_history(path)
    except BetsError:
        return None
    removed = [c for c in changes if c.change == "removed" and c.bet.id == bet_id]
    return removed[-1] if removed else None


def player_to_name(bet: Bet, now: datetime) -> bool:
    """Whether naming its player, as `bets player` does, is what an open bet still needs
    before it can get a closing price: a prop matched to its game without its player,
    whose game has not kicked off. A prop not yet matched names its player as it is matched.
    One at a book whose prices are not read can be given it all the same, since `exposure`
    counts an NFL prop on its player.
    """
    return (
        bet.is_open
        and not bet.is_parlay
        and bet.event_id is not None
        and bet.player is None
        and bet.market.startswith("player_")
        and not _kicked_off(bet, None, now)
    )


def _no_player_to_name(bet: Bet) -> str:
    """Why an open bet without its player is not given one from the page, as
    `player_to_name` found: it is not a prop of its own, it is not matched to its game, or
    its game has kicked off."""
    if bet.is_parlay or not bet.market.startswith("player_"):
        return f"bet #{bet.id} is not a player prop, so it has no player to name"
    if bet.event_id is None:
        return f"bet #{bet.id} is not matched to its game yet. Name its player as you match it."
    return f"bet #{bet.id} will not get a closing price: its game has kicked off"


@dataclass(frozen=True)
class Due:
    """What reading closing prices now would read, as `bets close` reads them."""

    # How soon a game must kick off for its price to be read.
    window: timedelta
    # The bets and legs due on a moneyline, a spread or a total, each market read for
    # every game of its sport at once.
    featured: list[Target]
    # Those on a player prop or an alternate line, read one game at a time, and only when
    # asked for.
    props: list[Target]
    # With nothing due, the bet or leg whose game kicks off next, when one can get a
    # closing price later.
    upcoming: Target | None

    @property
    def reads(self) -> list[PropRead]:
        """The one-game reads the props and alternate lines need, beside the read of every
        game of a sport the rest need."""
        return prop_reads(self.props, featured_markets(self.featured))

    @property
    def prop_credits(self) -> int:
        """The most the reads of one game at a time could cost, in credits, before any is
        reused."""
        return sum(credit_cost(read.markets, CONSENSUS_BOOKS) for read in self.reads)

    @property
    def minutes(self) -> int:
        return int(self.window.total_seconds() // 60)


def closing_due(bets: Sequence[Bet], now: datetime, window: timedelta = CLOSING_WINDOW) -> Due:
    """The open bets and legs whose closing prices a read now would read, as `bets close`
    reads them: those whose games kick off within `window`."""
    wanted = due(bets, now, window)
    upcoming = None if wanted else next_due(bets, now)
    return Due(
        window,
        [target for target in wanted if not target.by_game],
        [target for target in wanted if target.by_game],
        upcoming,
    )


def featured_markets(featured: Sequence[Target]) -> dict[str, list[str]]:
    """The markets a read of the featured bets and legs needs, by sport. Each is read for
    every game of its sport at once, at a credit for each market."""
    return {
        sport: sorted({target.pick.market for target in featured if target.sport == sport})
        for sport in sorted({target.sport for target in featured})
    }


def next_up(found: Due, now: datetime) -> str | None:
    """The bet or leg whose game kicks off next, and when, for a moment with none due."""
    upcoming = found.upcoming
    if upcoming is None or upcoming.pick.kickoff is None:
        return None
    return (
        f"The next is {what(upcoming)}, {upcoming.pick.event}, "
        f"{when(upcoming.pick.kickoff, now.tzinfo)}."
    )


def _close(args: argparse.Namespace, path: Path, now: datetime, odds: OpenOdds) -> str:
    if args.within <= 0:
        raise BetLogError("--within is a number of minutes above zero")
    window = timedelta(minutes=args.within)
    return read_closes(
        path, now, odds, window=window, props=args.props, refresh=args.refresh, steps=COMMANDS
    )


def read_closes(  # noqa: PLR0913 - each is one of `bets close`'s options, by name
    path: Path,
    now: datetime,
    odds: OpenOdds,
    *,
    window: timedelta = CLOSING_WINDOW,
    props: bool = False,
    refresh: bool = False,
    steps: Steps,
) -> str:
    """Read the closing prices of the open bets and legs whose games kick off within
    `window`, keep them in the log, and say what was read, as `bets close` does.

    The three main markets cost a credit each for every game of a sport. The player props
    and alternate lines are read only with `props`, a game at a time. Prices read in the
    last ten minutes are reused for no credits, unless `refresh` was asked for. A step still
    to take, such as reading the props, is named as `steps` names it: a command, or the web
    app's button.

    The prices are read with the log let go, and kept in it as `keep_closes` does.
    """
    bets = read_log(path)
    found = closing_due(bets, now, window)
    if not found.featured and not found.props:
        text = (
            "No open bet that can get a closing price kicks off in the next "
            f"{found.minutes} minutes, so no price was read."
        )
        upcoming = next_up(found, now)
        return text if upcoming is None else f"{text}\n{upcoming}"
    reads = found.reads if props else []
    reading = [*found.featured, *found.props] if props else found.featured
    unread = [] if props else _props_unread(found, steps)
    if not reading:
        return "\n".join(unread)
    with odds() as source:
        events, failed = read_prices(source, found.featured, reads)
        if reads:
            cache = (
                "--refresh reads every game again."
                if refresh
                else "A game read in the last ten minutes costs none."
            )
            kind = by_game_kind(target.pick.market for target in found.props)
            unread = [
                f"Reading the {kind} on {count(len(reads), 'game')} could cost up to "
                f"{count(found.prop_credits, 'credit')}. {cache}"
            ]
        usage = source.usage()
    # A game whose props could not be read leaves those props unread, and the rest stands.
    answered = [target for target in reading if not failure(target, failed)]
    result = keep_closes(path, answered, events, now)
    unanswered = [
        Missed(target, reason.message)
        for target in reading
        if (reason := failure(target, failed)) is not None
    ]
    result = Capture(result.bets, result.captured, [*result.missed, *unanswered])
    return render_capture(result, now, usage, unread, steps=steps)


def keep_closes(
    path: Path, answered: Sequence[Target], events: Sequence[Event], now: datetime
) -> Capture:
    """Keep the closing prices read for `answered` in the log as it is now.

    Prices are read with the log let go, since props are read a game at a time and the
    reads can take a while. So the log is read again here, and held from that read to the
    write: a bet added or settled during the read is kept as the owner left it, and a bet
    settled meanwhile gets no closing price.
    """
    with log_lock(path):
        bets = read_log(path, missing_ok=True)
        current = {(target.bet.id, target.leg): target for bet in bets for target in targets(bet)}
        fresh = [
            current[(target.bet.id, target.leg)]
            for target in answered
            if (target.bet.id, target.leg) in current
        ]
        result = capture(bets, fresh, events, now)
        if result.captured:
            write_log(path, result.bets)
    return result


@dataclass(frozen=True)
class PropFailure:
    """Why one game's props could not be read: the words, and the provider's error."""

    message: str
    error: OddsError


def read_prices(
    source: OddsSource, featured: Sequence[Target], reads: Sequence[PropRead]
) -> tuple[list[Event], dict[str, PropFailure]]:
    """Every game with the markets the wanted bets and legs are on, and why the props or
    alternate lines of any game could not be read, by the game's id.

    The three main markets are read for every game of a sport at once, and each market
    costs a credit, so only the ones an open bet is on are read. Props and alternate lines
    are read one game at a time, and added to that game's event so it is one event. A game
    the provider will not answer for, such as for a misspelled market, is left out, so the
    prices already paid for are still kept.
    """
    events: list[Event] = []
    failed: dict[str, PropFailure] = {}
    for sport, markets in featured_markets(featured).items():
        events += source.odds(sport, markets, CONSENSUS_BOOKS)
    for read in reads:
        try:
            game = source.event_odds(read.sport, read.event_id, read.markets, CONSENSUS_BOOKS)
        except OddsNotFoundError:
            # The game is gone from the provider's list, which the capture then says.
            continue
        except OddsError as error:
            asked = ", ".join(read.markets)
            failed[read.event_id] = PropFailure(
                f"the {by_game_kind(read.markets)} on this game ({asked}) could not be read: "
                f"{str(error).rstrip('.')}",
                error,
            )
            continue
        events = with_game(events, game)
    return events, failed


def failure(target: Target, failed: Mapping[str, PropFailure]) -> PropFailure | None:
    """Why the game of a prop or an alternate line could not be read, or None when it was
    or the target is read with every game of its sport."""
    if not target.by_game or target.pick.event_id is None:
        return None
    return failed.get(target.pick.event_id)


def what(target: Target) -> str:
    """A bet, or a parlay's leg, by its number."""
    if target.leg is None:
        return f"bet #{target.bet.id}"
    return f"leg {target.leg + 1} of bet #{target.bet.id}"


def names(chosen: Sequence[Target]) -> str:
    """Bets and legs by their numbers, as in "bet #1, leg 2 of bet #3 and bet #4"."""
    named = [what(target) for target in chosen]
    return named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"


def props_cost(found: Due) -> str:
    """How the props and alternate lines due are read, and the most they could cost."""
    kind = by_game_kind(target.pick.market for target in found.props)
    return (
        f"{kind.capitalize()} are read one game at a time, and these could cost up to "
        f"{count(found.prop_credits, 'credit')}."
    )


def _props_unread(found: Due, steps: Steps) -> list[str]:
    """What `close` says about the props and alternate lines it did not read: how many, and
    what they cost."""
    if not found.props:
        return []
    return [
        f"Not read: {by_game_count(found.props)} on {count(len(found.reads), 'game')}. "
        f"{props_cost(found)} {steps.close_props} to read them."
    ]


def _open_bet(path: Path, bets: list[Bet], bet_id: int, now: datetime) -> Bet:
    bet = _find(path, bets, bet_id, now)
    if not bet.is_open:
        raise BetLogError(f"bet #{bet.id} has settled, so it needs no closing price")
    return bet


@dataclass(frozen=True)
class ToMatch:
    """What matching an open bet to its game asks for, as `bets link` or `bets leg` takes
    it, for a form that asks for no more than that."""

    # The number of the parlay's leg to match next, or None for a bet of its own.
    leg: int | None = None
    # The parlay's count of legs, or None when it was logged without one, which matching
    # its first leg asks for.
    legs: int | None = None
    # The parlay's sport, which the leg is in unless it is given one of its own.
    sport: str | None = None
    # Whether a bet of its own needs its line, and its player, for a closing price.
    line: bool = False
    player: bool = False


def to_match(bet: Bet, now: datetime) -> ToMatch | None:
    """What of an open bet is still to be matched to its game: the bet itself, as `bets
    link` matches it, or a parlay's next leg, as `bets leg` does. None when there is nothing
    to match, or when matching a bet of its own would give it no closing price, such as once
    its game has kicked off.

    A parlay's legs are asked for until every one is in, closing price or none, since they
    say which games it counts on. So is the game of a bet at a book whose prices are not
    read, while a bet like it elsewhere could still get one.
    """
    if bet.is_parlay:
        if not legs_to_match(bet):
            return None
        return ToMatch(leg=len(bet.legs) + 1, legs=bet.leg_count, sport=bet.sport)
    if not bet.is_open or bet.event_id is not None:
        return None
    if bet.kickoff is not None and bet.kickoff <= now:
        return None
    on_a_player = _on_a_player(bet)
    prop = on_a_player and MARKET_KEY.fullmatch(bet.market) is not None
    if bet.market not in TEAM_MARKETS and not prop:
        return None
    return ToMatch(
        line=bet.point is None and _needs_line(bet.market, bet.selection, bet.player),
        player=bet.player is None and on_a_player,
    )


@dataclass(frozen=True)
class Link:
    """What matching a bet in the log to its game takes, as `bets link` takes it, from the
    command line or the web app.

    Each field is the option of the same name, as typed: `game` is part of a team's name,
    and `kickoff` the day of the game, in Eastern time.
    """

    game: str
    kickoff: str | None = None
    pick: str | None = None
    player: str | None = None
    point: float | None = None


def _link(args: argparse.Namespace, path: Path, now: datetime, odds: OpenOdds) -> str:
    link = Link(
        game=args.game, kickoff=args.kickoff, pick=args.pick, player=args.player, point=args.point
    )
    return link_bet(path, args.id, link, now, odds, fields=LINK)


def link_bet(  # noqa: PLR0913 - `fields` names the caller's fields in a refusal
    path: Path,
    bet_id: int,
    link: Link,
    now: datetime,
    odds: OpenOdds,
    *,
    fields: MatchFields,
) -> str:
    """Match a bet logged in the owner's own words to its game, and say so, as `bets link`
    does, so it can get a closing price. The bet's row as it was, in those words, goes to
    the log's history first, so an import still knows the bet by it.

    The game is looked up at the odds provider, which reads the list of games and is free.
    The log is let go during the look-up, and refuses the change if the bet changed in it
    meanwhile. A refusal names the fields it asks for as `fields` does: the command line's
    options, or a form's boxes.
    """
    bets = read_log(path)
    bet = _open_bet(path, bets, bet_id, now)
    if bet.is_parlay:
        raise BetLogError(
            f"bet #{bet.id} is a parlay. Match each of its legs to its game with "
            f"`sportstools bets leg {bet.id}`."
        )
    if bet.event_id is not None:
        raise BetLogError(f"bet #{bet.id} is matched to its game already: {bet.event}")
    if link.point is not None and bet.point is not None:
        raise BetLogError(f"bet #{bet.id} has its line already: {bet.point:g}")
    if link.player is not None and bet.player is not None:
        raise BetLogError(f"bet #{bet.id} names its player already: {bet.player}")
    point = bet.point if link.point is None else link.point
    player = bet.player if link.player is None else link.player
    selection = link.pick or bet.selection
    _check_line(bet.market, selection, player, point, fields)
    kickoff = _moment(link.kickoff, fields.kickoff) if link.kickoff else bet.kickoff
    with odds() as source:
        events = source.events(bet.sport)
        event = find_game(events, link.game, bet.placed, now, fields=fields, kickoff=kickoff)
    try:
        side = side_of(bet.market, selection, teams_of(event))
    except BetLogError as error:
        text = str(error).removesuffix(" Name one of the teams.")
        raise BetLogError(f"{text} {fields.side}") from None
    changed = _new_bet(
        bet.model_dump()
        | {
            "event": game_text(event),
            "kickoff": event.kickoff,
            "event_id": event.event_id,
            "selection": side,
            "player": player,
            "point": point,
        }
    )
    _keep_change(path, bet, changed, matching(bet, now))
    lines = [
        f"Matched bet #{changed.id} to its game: {pick(changed)}",
        f"    {changed.event}, {when(event.kickoff, now.tzinfo)}",
        _closing_hint(changed, event, now, fields),
        _earlier_row(path, ""),
    ]
    return "\n".join(lines)


def _keep_change(path: Path, read: Bet, changed: Bet, change: Change | None = None) -> None:
    """Write `changed` over the bet in the log, read again and held to the write, if the
    log still holds the bet as `read`: its game was looked up with the log let go. `change`
    is what the log's history keeps of it, if anything."""
    with log_lock(path):
        bets = read_log(path)
        if find(bets, read.id) != read:
            raise BetLogError(
                f"bet #{read.id} changed in the log while its game was looked up. Nothing "
                "was changed: try again."
            )
        with kept(path, change) if change is not None else nullcontext():
            write_log(path, replace(bets, changed))


@dataclass(frozen=True)
class NewLeg:
    """One leg of a parlay in the log to match to its game, as `bets leg` takes it, from
    the command line or the web app.

    Each field is the option of the same name, as typed: `game` is part of a team's name,
    `kickoff` the day of the game, in Eastern time, and `sport` the leg's own when it is not
    the parlay's.
    """

    game: str
    market: str
    pick: str
    kickoff: str | None = None
    player: str | None = None
    point: float | None = None
    sport: str | None = None
    legs: int | None = None


def _leg(args: argparse.Namespace, path: Path, now: datetime, odds: OpenOdds) -> str:
    leg = NewLeg(
        game=args.game,
        market=args.market,
        pick=args.pick,
        kickoff=args.kickoff,
        player=args.player,
        point=args.point,
        sport=args.sport,
        legs=args.legs,
    )
    return match_leg(path, args.id, leg, now, odds, fields=LEG)


def _check_repeated(bet: Bet, new: Leg) -> None:
    """Refuse a leg the parlay has already, as when a form is sent again after its answer was
    lost. No parlay has one twice, and a leg cannot be taken out again.

    It is the same leg on the same side, line and player of a game, as `_on` compares them, and
    with the same suffix: a form sent again has the very same name, so "Pat Shooter Jr." is not
    the "Pat Shooter" of an earlier leg but his son.
    """
    player = plain_name(new.player or "")
    for number, leg in enumerate(bet.legs, 1):
        if _on(leg) == _on(new) and plain_name(leg.player or "") == player:
            raise BetLogError(
                f"bet #{bet.id} has that leg already, as leg {number}: {leg_side(leg)}, "
                f"{leg.event}. No leg was added."
            )


def match_leg(  # noqa: PLR0913 - `fields` names the caller's fields in a refusal
    path: Path,
    bet_id: int,
    new: NewLeg,
    now: datetime,
    odds: OpenOdds,
    *,
    fields: MatchFields,
) -> str:
    """Match the next leg of a parlay in the log to its game, and say so, as `bets leg`
    does. The parlay can get a closing price once every leg is matched, unless two are on one
    game, and it counts on the game of each leg matched either way.

    The game is looked up at the odds provider, among those of the leg's own sport when it
    names one and of the parlay's otherwise, which reads the list of games and is free.
    The log is let go during the look-up, and refuses the change if the bet changed in it
    meanwhile. A refusal names the fields it asks for as `fields` does: the command line's
    options, or a form's boxes.
    """
    bets = read_log(path)
    bet = _open_bet(path, bets, bet_id, now)
    if not bet.is_parlay:
        raise BetLogError(
            f"bet #{bet.id} is not a parlay. A bet of its own is matched to its game with "
            f"`sportstools bets link {bet.id}`."
        )
    if new.legs is not None and bet.leg_count is not None and new.legs != bet.leg_count:
        raise BetLogError(f"bet #{bet.id} was logged with {bet.leg_count} legs")
    legs = new.legs or bet.leg_count
    if legs is None:
        raise BetLogError(fields.legs.format(id=bet.id))
    if len(bet.legs) >= legs:
        raise BetLogError(f"all {legs} legs of bet #{bet.id} are matched already")
    market = new.market
    _check_leg_market(market, new.player, fields)
    _check_line(market, new.pick, new.player, new.point, fields)
    kickoff = _moment(new.kickoff, fields.kickoff) if new.kickoff else None
    sport = new.sport or bet.sport
    with odds() as source:
        events = source.events(sport)
        event = find_game(events, new.game, bet.placed, now, fields=fields, kickoff=kickoff)
    leg = {
        "event": game_text(event),
        "event_id": event.event_id,
        "kickoff": event.kickoff,
        "market": market,
        "selection": side_of(market, new.pick, teams_of(event)),
        "player": new.player,
        "point": new.point,
        # Kept only for a leg in another sport than the parlay's.
        "sport": None if sport == bet.sport else sport,
    }
    held = [each.model_dump(exclude_none=True) for each in bet.legs]
    changed = _new_bet(bet.model_dump() | {"leg_count": legs, "legs": [*held, leg]})
    _check_repeated(bet, changed.legs[-1])
    # A leg only adds to the parlay, whose own words stay, so its history keeps no row.
    _keep_change(path, bet, changed)
    number = len(changed.legs)
    added = changed.legs[-1]
    lines = [
        f"Matched leg {number} of {legs} of bet #{changed.id}: {leg_side(added)}",
        f"    {added.event}, {when(added.kickoff, now.tzinfo)}",
    ]
    if not targets(changed, now):
        # No close is read for it any more, as with two legs on one game.
        lines.append(parlay_waiting(changed, now, steps=fields.steps) or "")
    else:
        text = (
            f"{fields.steps.close} within an hour of each leg's kickoff to read its closing price."
        )
        if not complete(changed):
            left = legs - number
            text += (
                f" {count(left, 'more leg')} to match before the parlay can get one. "
                f"{TWO_ON_ONE_GAME}"
            )
        lines.append(text)
    return "\n".join(lines)


__all__ = ["BetsError", "add_parser", "run"]
