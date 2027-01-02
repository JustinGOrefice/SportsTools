"""The smart bets list, as text for the terminal.

It holds a provider's prices and the owner's stakes, so it is printed and never committed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sportstools.bets.report import log_unread
from sportstools.odds.consensus import TYPICAL_ESTIMATE_MISS, FairChance
from sportstools.odds.metered import Spent
from sportstools.odds.models import BOOK_NAMES, SPORT_WIDE_MARKETS, Event, Usage, owner_books
from sportstools.odds.pa_markets import LIST_NAME
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.optimizer import (
    SPORT_NAMES,
    game_gone,
    still_to_be_played,
    teams_said,
)
from sportstools.promos.report import (
    RESULTS_NOTE,
    age,
    american,
    game,
    landed,
    landing,
    money,
    pick,
    spent_note,
    usage_note,
    when,
)
from sportstools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MIN_EDGE,
    SmartBet,
    Stake,
    StakeLimits,
)
from sportstools.smart_bets.rules import StakePlan

KELLY_NOTE = (
    "A stake is a fraction of the Kelly amount, because the full amount assumes the fair "
    "chance is exactly right. Bets on one game tend to win or lose together, so they "
    "share one maximum stake."
)

BY_HAND_NOTE = "Every bet is placed by you, by hand, in your own account, while in Pennsylvania."

NOTES = (
    "The edges are small estimates. Most posted prices lose money on average, and a list "
    "with nothing on it is the usual result.",
    "A fair chance is the average across the books read, with each book's margin removed. "
    "It is an estimate, and prices move: check the price in the app before you bet.",
    KELLY_NOTE,
    BY_HAND_NOTE,
)

# Shown with every list, an empty one included.
HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER."

NO_LIMITS_NOTE = (
    "No bankroll was given, so each stake is a share of one. Pass --bankroll for dollars, "
    "or set your bankroll rules in bankroll.toml."
)

# How the rules hold a stake, without where to see them.
RULES_HELD = (
    "The stakes are held to your bankroll rules as they stand now, with your bet log "
    "counted in, and your open bets on a game count toward its maximum stake. A parlay "
    "counts whole on each game its legs are matched to."
)

RULES_NOTE = f"{RULES_HELD} `sportstools bets bankroll` shows the rules."


@dataclass(frozen=True)
class SmartBetReport:
    # When the list was made, in the time zone its times are shown in.
    generated: datetime
    # Largest edge first, with stakes when there are limits.
    bets: Sequence[SmartBet]
    # How many upcoming games had prices to look through.
    games: int
    min_edge: float = DEFAULT_MIN_EDGE
    kelly_fraction: float = DEFAULT_KELLY_FRACTION
    # The limits the stakes were held to. None when no bankroll was given.
    limits: StakeLimits | None = None
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # Why the bankroll rules allow no stake now, such as "your loss limit is reached".
    # None when they allow one, and when there are no rules.
    withheld: str | None = None
    # Whether the limits come from the bankroll rules and the bet log.
    from_rules: bool = False
    # The numbers of the open bets in the log that could be on a game listed here but name
    # no game at the odds provider, so no game's maximum stake counts them.
    uncounted: Sequence[int] = ()
    # The sport looked through, by The Odds API's name for it.
    sport: str = NFL
    # How many games the prices read hold, whether or not a book prices them yet, and how
    # many of those have started.
    held: int = 0
    started: int = 0
    # Each book and market asked for that the Pennsylvania markets list does not have for
    # the sport, so no price in it was listed.
    unlisted: Sequence[tuple[str, str]] = ()
    # Whether any prices were read. None are when the list has none of the markets asked
    # for at any of the owner's books.
    read: bool = True
    # The player prop markets read, and in how many games.
    props: Sequence[str] = ()
    prop_games: int = 0
    # The games they were to be read in that the odds provider no longer has.
    gone: Sequence[Event] = ()
    # The teams named to read them for, by a part of each name, and those of them that no listed
    # game has. None when no game was listed.
    teams: Sequence[str] = ()
    unknown_teams: Sequence[str] = ()
    # Whether no price was read at all though games are listed, as none was one to read props in.
    unread: bool = False
    # Why nflverse's results could not be read for the chance of a push, when they could
    # not. None when they were read, or not needed.
    push_error: str | None = None
    # The credits the read used, when they were counted.
    spent: Spent | None = None
    # The numbers of the open parlays in the log with a leg that could be on a game listed
    # here but is not matched to one. Only the games they are matched to count them.
    part_counted: Sequence[int] = ()
    # The numbers among `uncounted` that are parlays with no leg matched to a game yet.
    uncounted_parlays: Sequence[int] = ()
    # Why the bet log could not be read, when the list was made without it. None when it was
    # read, and when there is none yet.
    log_error: str | None = None
    # Why the log's history could not be read, when a bet listed as new may be one in the log
    # whose note was added later. None otherwise.
    history_error: str | None = None


def percent(share: float) -> str:
    """A share as a percentage with no more decimals than it needs: 1%, 2.5%."""
    return f"{round(share * 100.0, 2):g}%"


def sport_name(sport: str) -> str:
    """A sport as the list names it, such as "the NHL", or by its key for one with no name."""
    return SPORT_NAMES.get(sport, sport)


def pushes_unmeasured(sport: str) -> str | None:
    """What a sport's edges leave out that the NFL's count. None for the NFL."""
    if sport == NFL:
        return None
    return (
        "The chance of a push, when the result lands exactly on the line and the stake comes "
        "back, has been measured for the NFL only. An edge on a whole-number spread or total "
        f"for {sport_name(sport)} does not count it, and is a little high."
    )


def _games(count: int) -> str:
    return "1 upcoming game" if count == 1 else f"{count} upcoming games"


def _summary(report: SmartBetReport) -> str:
    floor = f"the fair price by {percent(report.min_edge)} or more"
    if not report.read:
        return (
            f"None of the markets asked for is on {LIST_NAME} for {sport_name(report.sport)} at "
            f"{owner_books('or')}, so no prices were read. Add a market to pa-markets.toml once "
            "you have seen it offered there in Pennsylvania."
        )
    if not report.games:
        return _no_games(report)
    if not report.bets:
        return (
            f"No price at {owner_books('or')} beats {floor}, in "
            f"{_games(report.games)}. That is the usual result: most posted prices lose "
            "money on average."
        )
    prices = "1 price" if len(report.bets) == 1 else f"{len(report.bets)} prices"
    verb = "beats" if len(report.bets) == 1 else "beat"
    return f"{prices} at {owner_books('and')} {verb} {floor}, in {_games(report.games)}."


def _no_games(report: SmartBetReport) -> str:
    """Why no game could be looked through. The season is over only when there is no game at
    all: prices are shown for up to a day, and every game in them can have started since."""
    sport = sport_name(report.sport)
    if report.unread:
        return f"No prices were read for {sport}."
    if report.held and report.started == report.held:
        return (
            f"Every game in the prices last read for {sport} has started. A new read shows "
            "whether others have prices now."
        )
    none = f"The odds provider shows no upcoming games with prices for {sport}."
    return none if report.held else f"{none} That is usual between seasons."


def _limits(report: SmartBetReport) -> str | None:
    limits = report.limits
    if not report.bets:
        return None
    if report.withheld is not None:
        return f"{no_stake_now(report.withheld)} The prices are listed without stakes."
    if limits is None:
        return None
    total = sum(bet.stake.amount for bet in report.bets if bet.stake)
    in_all = ""
    if limits.loss_room is not None and limits.loss_room < limits.budget:
        in_all = (
            f" and {money(limits.loss_room)} in all, which is what is left before your loss limit"
        )
    return (
        f"Stakes are {percent(report.kelly_fraction)} of the Kelly amount on a "
        f"{_pot(report.from_rules)} of {money(limits.budget)}, with at most "
        f"{money(limits.max_stake)} on one game{in_all}. Together they come to {money(total)}."
    )


def no_stake_now(why: str) -> str:
    """That the bankroll rules allow no stake, and why."""
    return f"Your bankroll rules allow no new stake now, because {why}."


def _props(report: SmartBetReport) -> str | None:
    """Which player props were read, and in how many games."""
    if not report.read or not report.props:
        return None
    markets = _and(list(report.props))
    gone = ""
    if report.gone:
        gone = f" {game_gone(report.gone, '{its} player props are not counted')}"
        # The read of the whole sport can have brought prices on one of them.
        listed = {bet.leg.event.event_id for bet in report.bets}
        if on_them := [game for game in report.gone if game.event_id in listed]:
            gone += f" {still_to_be_played(on_them)}"
    coming = bool(report.prop_games or report.gone)
    teams = teams_said(report.teams, report.unknown_teams, "--sport", coming=coming)
    more = "".join([gone, *(f" {said}" for said in teams)])
    if not report.prop_games:
        return f"No game that has not kicked off was read for player props ({markets}).{more}"
    count = "1 game" if report.prop_games == 1 else f"{report.prop_games} games"
    return f"Player props ({markets}) were read in {count}, one game at a time.{more}"


def _push_error(report: SmartBetReport) -> str | None:
    """Why no whole-number line has the chance of a push counted, when one is listed."""
    if report.push_error is None or not any(bet.can_push for bet in report.bets):
        return None
    return (
        f"The chance of a push could not be worked out ({report.push_error}), so no edge on "
        "a whole-number line counts it, and each such edge is a little high."
    )


def _log_error(report: SmartBetReport) -> str | None:
    """That the bet log could not be read, what the bets listed go without, and why."""
    if report.log_error is None or not report.bets:
        return None
    means = (
        "no bet listed here is looked for in it, and one you have logged already can be listed "
        "with a new stake"
    )
    # A share of a bankroll never counts the open bets, and the rules read the log themselves.
    if report.limits is not None and not report.from_rules:
        means += ". Nor does any open bet count toward its game's maximum stake"
    return log_unread(means, report.log_error)


def _history_error(report: SmartBetReport) -> str | None:
    """That the log's history could not be read, what that means for the bets listed, and why."""
    if report.history_error is None:
        return None
    means = "a bet you have logged already, and added a note to later, can be listed here as new"
    return log_unread(means, report.history_error, "bet log's history")


def _unlisted(report: SmartBetReport) -> str | None:
    """Which markets were left out at which book, when some were and others were read."""
    if not report.read or not report.unlisted:
        return None
    by_book: dict[str, list[str]] = {}
    for book, market in report.unlisted:
        by_book.setdefault(book, []).append(market)
    left_out = "; ".join(
        f"{_and(markets)} at {BOOK_NAMES.get(book, book)}" for book, markets in by_book.items()
    )
    return (
        f"Left out, because {LIST_NAME} (pa-markets.toml) does not have them for "
        f"{sport_name(report.sport)}: {left_out}."
    )


def _and(names: Sequence[str]) -> str:
    """The names joined as a sentence would join them: "a", "a and b", "a, b and c"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _uncounted(report: SmartBetReport) -> str | None:
    """The open bets that no game's maximum stake could count, when stakes are set."""
    if report.limits is None or not report.bets or not report.uncounted:
        return None
    numbers = ", ".join(str(number) for number in report.uncounted)
    if len(report.uncounted) == 1:
        text = (
            f"1 open bet (number {numbers}) was logged in your own words, with no game at the "
            "odds provider, so it is not counted toward any game's maximum stake. If it is on "
            "a game listed here, the stakes shown for that game do not allow for it."
        )
    else:
        text = (
            f"{len(report.uncounted)} open bets (numbers {numbers}) were logged in your own "
            "words, with no game at the odds provider, so they are not counted toward any "
            "game's maximum stake. If one is on a game listed here, the stakes shown for that "
            "game do not allow for it."
        )
    return f"{text} {_matching(report)}"


def _matching(report: SmartBetReport) -> str:
    """How the bets logged in the owner's words are matched to their games: a parlay leg by
    leg with `bets leg`, and any other bet with `bets link`, or with --game as it is logged."""
    game = "A bet is matched to its game with --game or `sportstools bets link`"
    leg = "`sportstools bets leg` matches a parlay's leg to its game"
    if not report.uncounted_parlays:
        return f"{game}."
    if len(report.uncounted_parlays) == len(report.uncounted):
        return f"{leg}."
    return f"{game}, and {leg}."


def _part_counted(report: SmartBetReport) -> str | None:
    """The open parlays that count only on some of their legs' games, when stakes are set."""
    if report.limits is None or not report.bets or not report.part_counted:
        return None
    numbers = ", ".join(str(number) for number in report.part_counted)
    if len(report.part_counted) == 1:
        who = f"1 open parlay (number {numbers}) has one or more legs not matched to a game, so it"
    else:
        who = (
            f"{len(report.part_counted)} open parlays (numbers {numbers}) have one or more legs "
            "not matched to a game, so each"
        )
    return (
        f"{who} counts only toward the maximum stake of the games it is matched to. If a leg "
        "not matched is on another game listed here, the stakes shown for that game do not "
        "allow for it. `sportstools bets leg` matches a leg to its game."
    )


def _pot(from_rules: bool) -> str:
    """What the stakes are a share of: the bankroll the rules leave now, or a budget given."""
    return "bankroll" if from_rules else "budget"


def stake_line(bet: SmartBet, plan: StakePlan, fraction: float = DEFAULT_KELLY_FRACTION) -> str:
    """What to put on a bet, and what held it there: in dollars, as a share of a bankroll
    when there are no limits, or nothing, with the reason."""
    if bet.logged is not None:
        return "Stake: nothing more, because this bet is in your log already."
    if bet.stake is not None:
        return _stake(bet, bet.stake, plan, fraction)
    if plan.withheld is not None:
        return "Stake: nothing, under your bankroll rules."
    return _share(bet, fraction)


def _stake(bet: SmartBet, stake: Stake, plan: StakePlan, fraction: float) -> str:
    share = f"{percent(fraction)} of the Kelly amount"
    if stake.held_by is None and stake.amount <= 0.0:
        return f"Stake: nothing, because {share} is less than a cent at this bankroll."
    if stake.held_by is None:
        return f"Stake: {money(stake.amount)}, which is {share}."
    amount = money(stake.amount) if stake.amount > 0.0 else "nothing"
    on_game = plan.limits.on_game(bet.leg.event.event_id) if plan.limits else 0.0
    already = f", and you have {money(on_game)} on this game in open bets" if on_game else ""
    reason = {
        "max_stake": "held to your maximum stake",
        "game": f"because bets on one game share one maximum stake{already}",
        "budget": f"which is what is left of your {_pot(plan.from_rules)}",
        "loss_limit": "which is what is left before your loss limit",
    }[stake.held_by]
    return f"Stake: {amount}, {reason}. {share} would be {money(stake.wanted)}."


def _share(bet: SmartBet, fraction: float) -> str:
    return (
        f"Stake: {percent(bet.kelly * fraction)} of your bankroll, which is "
        f"{percent(fraction)} of the Kelly share of {percent(bet.kelly)}."
    )


def edge_line(bet: SmartBet) -> str:
    return f"Estimated edge: {bet.edge:.1%}, or {money(bet.edge * 100.0)} for each $100 staked."


def _bet(number: int, bet: SmartBet, report: SmartBetReport) -> str:
    now = report.generated
    leg, chance = bet.leg, bet.leg.chance
    books = "1 book" if chance.books == 1 else f"{chance.books} books"
    if_not = " if it is not a push" if bet.push is not None else ""
    # A player prop names its market, as one player can have several at the same line.
    market = "" if leg.market in SPORT_WIDE_MARKETS else f" ({leg.market})"
    lines = [
        f"{number}. {pick(leg)}{market}",
        f"     {game(leg, now.tzinfo)}",
        (
            f"     Fair chance {chance.probability:.1%} from {books}{if_not}, which is a fair "
            f"price of {american(bet.fair_price)}. Price seen {age(now - leg.updated)} ago."
        ),
    ]
    if chance.estimated:
        lines.append(f"     {estimated(chance)}")
    if bet.can_push:
        lines.append(f"     {push_line(bet)}")
    lines.append(f"     {edge_line(bet)}")
    if bet.suspect:
        lines.append(
            "     Check before betting: an edge this large usually means a price has moved "
            "or the line is different."
        )
    plan = StakePlan(report.limits, report.withheld, report.from_rules)
    lines.append(f"     {stake_line(bet, plan, report.kelly_fraction)}")
    lines += [
        f"     {BOOK_NAMES.get(leg.book, leg.book)} has the same bet at {american(leg.price)}."
        for leg in bet.others
    ]
    return "\n".join(lines)


def estimated(chance: FairChance) -> str:
    """What to say of a fair chance that rests, in part or in whole, on lines a book has with one
    side, or with a side twice."""
    if chance.estimated == chance.books:
        who = "None of the books prices each side of this line once"
    elif chance.estimated == 1:
        who = "1 of the books does not price each side of this line once"
    else:
        who = f"{chance.estimated} of the books do not price each side of this line once"
    return (
        f"{who}, so its fair chance was estimated from the nearest line it prices in full. "
        f"Where that could be checked it was about {TYPICAL_ESTIMATE_MISS:g} points out on "
        "average, and a little high, which can make an edge that is not there."
    )


def push_line(bet: SmartBet) -> str:
    """What a whole-number line's chance of a push is, and what it does to the bet."""
    lands = landing(bet.leg)
    found = bet.push
    if found is None:
        return (
            f"{lands}, which is a push, and the chance of that is not counted, so the edge "
            "is a little high."
        )
    return (
        f"{lands}, which is a push: the stake comes back. "
        f"{landed(found, bet.leg)} So it wins {bet.win_chance:.1%} of the time and "
        f"loses {bet.lose_chance:.1%}, and the edge counts only the games that are not a push."
    )


def _credits(count: int) -> str:
    return "1 credit" if count == 1 else f"{count} credits"


def render_cost(sport_wide: int, games: int, one_game: int) -> str:
    """What reading the smart bets' prices would cost, before a credit is spent.

    `sport_wide` is the read of the main markets for every game at once, and `one_game`
    the reads of player props in `games` games one at a time, leaving out what is kept
    from the last ten minutes. Each is the most it can cost, as a game is charged only for
    the markets its books offer.
    """
    total = sport_wide + one_game
    if total == 0:
        return "Reading the prices for the smart bets costs no credits of The Odds API now."
    lines = [
        f"Reading the prices for the smart bets costs at most {_credits(total)} of The Odds API:"
    ]
    if sport_wide:
        lines.append(f"  {_credits(sport_wide)} for the main markets of every game at once")
    if games:
        count = "1 game" if games == 1 else f"{games} games"
        lines.append(f"  {_credits(one_game)} for player props in {count}, read one at a time")
    lines.append(
        "Prices read in the last ten minutes are reused at no cost and are not counted here, "
        "unless --refresh is given."
    )
    return "\n".join(lines)


def over_the_cap(one_game: int, cap: int) -> str:
    """Why nothing was read: the player props would cost more than allowed."""
    return (
        f"Nothing was read: the player props could cost {_credits(one_game)}, more than the "
        f"{_credits(cap)} allowed. Name fewer games with --games or fewer markets with "
        f"--props, or allow it with --max-credits {one_game}."
    )


def title(report: SmartBetReport) -> str:
    now = report.generated
    return f"Smart bets for {sport_name(report.sport)} at {when(now, now.tzinfo)}"


def summary(report: SmartBetReport) -> list[str]:
    """What was found, and how the stakes were set when there are any."""
    lines = [_summary(report)]
    for line in (
        _props(report),
        _limits(report),
        _log_error(report),
        _history_error(report),
        _push_error(report),
        pushes_unmeasured(report.sport) if any(bet.can_push for bet in report.bets) else None,
        _unlisted(report),
        _uncounted(report),
        _part_counted(report),
    ):
        if line is not None:
            lines.append(line)
    return lines


def sections(report: SmartBetReport) -> list[str]:
    """Each bet, as the lines the terminal shows for it."""
    return [_bet(number, bet, report) for number, bet in enumerate(report.bets, start=1)]


def footnotes(report: SmartBetReport) -> list[str]:
    """The notes under the list. The helpline is among them whatever the list holds."""
    notes = [*NOTES, HELPLINE] if report.bets else [HELPLINE]
    if report.bets and report.from_rules:
        notes.append(RULES_NOTE)
    elif report.bets and report.limits is None:
        notes.append(NO_LIMITS_NOTE)
    if any(bet.push is not None for bet in report.bets):
        notes.append(RESULTS_NOTE)
    if report.spent is not None:
        notes.append(spent_note(report.spent))
    if report.usage is not None:
        notes.append(usage_note(report.usage, report.generated.tzinfo))
    return notes


def render_text(report: SmartBetReport) -> str:
    """The list for the terminal."""
    heading = "\n".join([title(report), *summary(report)])
    return "\n\n".join([heading, *sections(report), "\n".join(footnotes(report))])
