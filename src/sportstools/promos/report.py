"""The promotions report, as text for the terminal.

It holds the owner's own promotions and a provider's prices, so it is printed and never
committed.
"""

import math
import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, tzinfo
from itertools import pairwise

from sportstools.bets.bankroll import Standing
from sportstools.odds.consensus import TRUSTED_BOOKS, TYPICAL_ESTIMATE_MISS, FairChance, family
from sportstools.odds.maths import EVEN_MONEY, Hedge, american_from_decimal
from sportstools.odds.metered import Spent
from sportstools.odds.models import (
    BOOK_NAMES,
    MONEYLINE,
    OUTRIGHTS,
    SPREADS,
    TOTALS,
    Event,
    Usage,
)
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NFL
from sportstools.promos import sgp_plus
from sportstools.promos.early_win import (
    GAMES_MEASURED,
    LONG_UNDERDOG,
    TEAM_GAMES_UNDER_TENTH,
    TENTH,
)
from sportstools.promos.legs import Leg
from sportstools.promos.models import (
    DEFAULT_BONUS_BET_VALUE,
    END_OF_DAY,
    PENNSYLVANIA,
    AnyPromotion,
    BetAndGet,
    BonusBet,
    BoostedPrice,
    DepositMatch,
    EarlyWin,
    KingOfTheCourt,
    NoSweat,
    ParlayBoost,
    ParlayInsurance,
    ProfitBoost,
)
from sportstools.promos.night_leader import LOWEST_CHANCE, POINTS_REBOUNDS_ASSISTS
from sportstools.promos.optimizer import (
    NO_FIT,
    PARLAY_PUSH,
    SPORT_NAMES,
    Option,
    Recommendation,
    boost_at,
    lead_and_lose,
)
from sportstools.promos.same_game import (
    NARROW_WINS,
    PROP_SPORTS,
    SIDE_TOTAL_LINKS,
    SameGameCheck,
    SameGameParlay,
    at_likely_price,
    boost_for,
)
from sportstools.promos.valuation import both_paid, parlay_price, parlay_probability
from sportstools.smart_bets.pushes import PushChance, measured

NOTES = (
    "Expected value is the average profit in dollars if the same bet were made many times.",
    "A fair chance is the average across the books read, with each book's margin removed. "
    "It is an estimate, and prices move: check the price in the app before you bet.",
    "Sportsbooks can limit accounts that only play promotions, so where a hedge is worked out, "
    "the play is shown without it as well. The choice is yours.",
    "Each promotion's own terms apply, and the tool checks only the limits entered with it.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
)

# Shown when a bet's push chance comes from nflverse's results.
RESULTS_NOTE = "Past results for the chance of a push: nflverse (CC BY 4.0)."

# Bet Better's closing win chances, credited as their licence asks: by name, with a link to
# the dataset and to the licence.
BET_BETTER = (
    "Bet Better (betbetter.world), https://doi.org/10.17632/5mygfmbjsj.1, CC BY 4.0. The "
    "licence is at https://creativecommons.org/licenses/by/4.0/."
)
# The sources Early Win's figures were fitted on, credited as their licences ask.
EARLY_WIN_NOTE = (
    "Early Win's chances of leading and losing come from a model fitted on regular-season NBA "
    "games, and a playoff game is valued with the same figure. The model was fitted on "
    "play-by-play from SportsDataverse's ESPN release (Data: SportsDataverse "
    f"(sportsdataverse.org), CC BY 4.0) and closing win chances from {BET_BETTER}"
)

# Where a King of the Court's chances come from, and what its worth rests on.
KING_NOTE = (
    "King of the Court's chances of leading the night come from the books' points, rebounds and "
    "assists lines for the games still to start, with how far players land from what is expected "
    "of them fitted on regular-season NBA box scores (Data: SportsDataverse "
    "(sportsdataverse.org), CC BY 4.0). They could not be checked on past lines. How many people "
    "share the pool is not known before the games. The likely share rests on the shares reported "
    "for six nights, so it is a rough guess."
)

# What an Early Win's play on a long underdog says beside it, and one under a tenth more.
EARLY_WIN_LONG_UNDERDOG = (
    f"For a team with under a {LONG_UNDERDOG:.0%} chance of winning, the chance of leading and "
    "losing, and so the value, may be a little high: over the seasons measured, teams with a "
    "10% to 20% chance led by 10 and lost about a fifth less often than the figure says, and "
    "a little less often at the other leads."
)
EARLY_WIN_FEW_MEASURED = (
    f"Under a {TENTH:.0%} chance, only {TEAM_GAMES_UNDER_TENTH} team-games were measured, so "
    "the figure is checked least there."
)

# The most the games read one at a time may cost in one run of `promos`, in credits.
# Player props and alternate lines are read a game at a time, at a credit for each market,
# so a profit boost on a full NFL slate's props costs about 16 credits for each market it
# names, of the 500 the free plan gives a month. Past this nothing is read, and the command
# says what the read would cost. It is a judgment, set to let one market through on a full
# slate. A boost on alternate spreads and totals both, on every game of a full slate, is
# past it: name its games, or allow more with --max-credits.
DEFAULT_MAX_GAME_CREDITS = 20

# Why a promotion has no hedge, at a book whose terms leave none to work out.
NO_HEDGE_BOOK = (
    "No hedge is worked out for a {book} promotion: its terms count hedging with bonus funds as "
    "abuse."
)

# What the lines on a promotion's play and on its hedge are headed. The web app puts the
# form that logs each bet under them.
BEST_PLAY = "Best play:"
BEST_PARLAY = "Best parlay, one leg from each game:"
BOOSTED_BET = "The bet, at its boosted price:"
PLAY_HEADINGS = frozenset({BEST_PLAY, BEST_PARLAY, BOOSTED_BET})
HEDGE_SAME_BET = "With a hedge, on the same bet:"
HEDGE_OTHER_BET = "With a hedge, on a different bet:"
HEDGE_HEADINGS = frozenset({HEDGE_SAME_BET, HEDGE_OTHER_BET})

HOUR = 60
DAY = 24 * HOUR
NOON = 12


@dataclass(frozen=True)
class PromoReport:
    # When the report was made, in the time zone its times are shown in.
    generated: datetime
    recommendations: Sequence[Recommendation]
    # Promotions whose time has passed that are still in the file: it was only read, or it
    # could not be rewritten without them.
    expired: Sequence[AnyPromotion] = ()
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # Where the owner's bankroll rules stand. None when there is no rules file, and then
    # no stake is held against any rule.
    standing: Standing | None = None
    # Promotions whose time had passed, taken out of the file.
    removed: Sequence[AnyPromotion] = ()
    # The credits the report's own read used. None when it did not count them, as on a
    # page made from prices already read.
    spent: Spent | None = None
    # Why nflverse's results could not be read for the chance of a push, when they could
    # not. None when they were read, or not needed.
    push_error: str | None = None


def money(amount: float) -> str:
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def american(price: float) -> str:
    return f"{american_from_decimal(price):+d}"


def at_least(price: float) -> str:
    """The shortest whole American odds at or above a decimal price.

    A break-even price is rounded toward the longer side, so that the odds shown are worth
    taking: +206.3 shows as +207, and -125.6 as -125.
    """
    exact = (price - 1.0) * 100.0 if price >= EVEN_MONEY else -100.0 / (price - 1.0)
    # A hair off a whole number is that number, not the one after it.
    return f"{math.ceil(round(exact, 6)):+d}"


def when(moment: datetime, zone: tzinfo | None, now: datetime | None = None) -> str:
    """A time as the books show it, with its zone: Sun Dec 13, 1:00 PM EST.

    Given `now`, a time in another year than now's carries its year, as in
    Sun Jan 6 2030, 11:59 PM EST. Without it a date far off reads as one near at hand.
    """
    local = moment.astimezone(zone)
    half = "AM" if local.hour < NOON else "PM"
    other_year = now is not None and now.astimezone(zone).year != local.year
    day = f"{local.day} {local.year}" if other_year else f"{local.day}"
    text = f"{local:%a %b} {day}, {local.hour % NOON or NOON}:{local:%M} {half}"
    return f"{text} {local:%Z}".strip()


def age(elapsed: timedelta) -> str:
    """How old a price is, to the minute."""
    minutes = int(elapsed.total_seconds() // 60)
    if minutes < 1:
        return "under a minute"
    if minutes < HOUR:
        return f"{minutes} min"
    if minutes < DAY:
        return f"{minutes // HOUR} h {minutes % HOUR} min"
    return f"{minutes // DAY} d {minutes % DAY // HOUR} h"


def pick(leg: Leg) -> str:
    """A bet as it would be read out: the side, the line, the price and the book."""
    outcome = leg.outcome
    side = f"{outcome.description}: {outcome.name}" if outcome.description else outcome.name
    if leg.market == MONEYLINE:
        side += " moneyline"
    elif leg.market == OUTRIGHTS:
        side += " to win"
    elif outcome.point is not None:
        # An alternate spread is signed as the main one is: Chiefs +6.5.
        spread = family(leg.market) == SPREADS
        side += f" {outcome.point:+g}" if spread else f" {outcome.point:g}"
    return f"{side} {american(leg.price)} at {BOOK_NAMES.get(leg.book, leg.book)}"


def bet_name(leg: Leg) -> str:
    """A bet without its price or its book, and for a prop with its market's name, as the bet
    log names a parlay's legs: Chiefs -3.5, or Pat Passer passing yards: Over 265.5."""
    return _named(leg)


def game(leg: Leg, zone: tzinfo | None, now: datetime | None = None) -> str:
    event = leg.event
    if leg.market == OUTRIGHTS:
        # A futures event has no teams: it is the competition, dated by when it is played,
        # which can be in another year.
        return f"{event.title or event.sport}, played from {when(event.kickoff, zone, now)}"
    return f"{_teams(event)}, {when(event.kickoff, zone)}"


# What a total counts in the sports that do not count points, by the first word of The Odds
# API's key for a sport.
_SCORED = {"icehockey": "goals", "soccer": "goals", "baseball": "runs"}


def landing(leg: Leg) -> str:
    """How the game can end on a bet's whole-number line, in words."""
    outcome = leg.outcome
    point = outcome.point or 0.0
    market = family(leg.market)
    if market == TOTALS:
        scored = _SCORED.get(leg.event.sport.partition("_")[0], "points")
        return f"The two teams can score exactly {point:g} {scored}"
    if market != SPREADS:
        return f"The result can land on exactly {point:g}"
    if point == 0:
        return "The game can end in a tie"
    side = "win" if point < 0 else "lose"
    return f"The {outcome.name} can {side} by exactly {abs(point):g}"


def landed(found: PushChance, leg: Leg) -> str:
    """The share of past games that landed on a bet's line, and which games they were."""
    seasons = (
        f"in {found.first_season}"
        if found.first_season == found.last_season
        else f"from {found.first_season} to {found.last_season}"
    )
    kind = "spread" if family(leg.market) == SPREADS else "total"
    # A spread at another number than its game's own goes by the games closed nearest to that.
    line = f"this {kind}" if found.spread is None else f"this game's spread of {found.spread:g}"
    reach = f"{found.reach:g} point{'' if found.reach == 1 else 's'}"
    near = f"closed at {line}" if found.reach == 0 else f"closed within {reach} of {line}"
    games = f"of the {found.games:,} NFL games {seasons} that {near}"
    if found.spread is None or found.favourite_by is None:
        return f"{found.probability:.1%} {games} landed on it."
    if found.spread == 0:
        return (
            f"{2 * found.probability:.1%} {games} ended with either team winning by exactly "
            f"{found.favourite_by}, and half of those are counted, {found.probability:.1%}."
        )
    if found.favourite_by == 0:
        ended = "in a tie"
    else:
        side = "favourite" if found.favourite_by > 0 else "underdog"
        ended = f"with the {side} winning by exactly {abs(found.favourite_by)}"
    return f"{found.probability:.1%} {games} ended {ended}."


def bonus_bets(promotion: NoSweat | BetAndGet | ParlayInsurance | KingOfTheCourt) -> str:
    return f"bonus bets (counted at {promotion.bonus_bet_value:g}% of face value)"


def describe(promotion: AnyPromotion) -> str:
    """What the promotion is, in one line."""
    return f"{BOOK_NAMES[promotion.book]} {_offer(promotion)}"


def _named_bet(promotion: BoostedPrice) -> str:
    """The bet a boosted price is on, as it was entered."""
    side = f"{promotion.player}: {promotion.pick}" if promotion.player else promotion.pick
    line = "" if promotion.point is None else f" {promotion.point:g}"
    return f"{side}{line} ({', '.join(promotion.market_keys)})"


def _offer(promotion: AnyPromotion) -> str:
    if isinstance(promotion, ParlayBoost | ParlayInsurance):
        return _parlay_offer(promotion)
    match promotion:
        case BonusBet():
            offer = f"bonus bet of {money(promotion.amount)}"
        case ProfitBoost():
            on = " on a single or a parlay" if promotion.parlays else ""
            offer = (
                f"{promotion.boost:g}% profit boost{on}, stake up to "
                f"{money(promotion.max_stake)}{_cap(promotion.max_extra)}"
            )
        case NoSweat():
            back = "cash" if promotion.refund_as == "cash" else bonus_bets(promotion)
            offer = (
                f"no-sweat bet up to {money(promotion.max_stake)}, "
                f"{promotion.refund:g}% back in {back} if it loses"
            )
        case DepositMatch():
            offer = (
                f"deposit match: {money(promotion.amount)} bonus once "
                f"{money(promotion.required_wagering)} has been wagered"
            )
        case BoostedPrice():
            offer = (
                f"boosted price: {_named_bet(promotion)} at {promotion.odds:+g}, stake up to "
                f"{money(promotion.max_stake)}"
            )
        case EarlyWin():
            offer = (
                f"Early Win: a moneyline paid as a win once its team leads by "
                f"{promotion.margin} points, stake up to {money(promotion.max_stake)}"
            )
        case KingOfTheCourt():
            offer = (
                f"King of the Court: bet {money(promotion.stake)} on an NBA player, get a share "
                f"of {money(promotion.pool)} in {bonus_bets(promotion)} if he has the night's "
                "most points, rebounds and assists"
            )
        case _:  # a bet-and-get, the only kind left
            offer = _bet_and_get_offer(promotion)
    return offer


def _bet_and_get_offer(promotion: BetAndGet) -> str:
    """A bet-and-get: what is wagered, and what it earns."""
    if promotion.over_several_bets:
        wager = f"wager {money(promotion.stake)} over one bet or more"
    else:
        wager = f"bet {money(promotion.stake)}"
    if promotion.reward is not None:
        get = (
            f"{promotion.reward} (not a bonus bet), counted at {money(promotion.bonus_value)}, "
            "your own value for it"
        )
    else:
        get = f"{money(promotion.bonus or 0.0)} in {bonus_bets(promotion)}"
    only = ", only if the bet wins" if promotion.requires_win else ""
    return f"{wager}, get {get}{only}"


def _parlay_offer(promotion: ParlayBoost | ParlayInsurance) -> str:
    stake = f"stake up to {money(promotion.max_stake)}"
    if isinstance(promotion, ParlayBoost):
        if promotion.grows:
            return (
                f"parlay boost that grows with the legs: {schedule(promotion)}, "
                f"{stake}{_cap(promotion.max_extra)}"
            )
        if promotion.min_legs is not None:
            return (
                f"{promotion.boost:g}% boost on a parlay of {promotion.min_legs} legs or more, "
                f"{stake}{_cap(promotion.max_extra)}"
            )
        ((legs, boost),) = promotion.schedule
        return f"{boost:g}% boost on a parlay of {legs} legs, {stake}{_cap(promotion.max_extra)}"
    return (
        f"insurance on a parlay of {promotion.legs} legs, {stake}, {promotion.refund:g}% "
        f"back in {bonus_bets(promotion)} if exactly one leg loses"
    )


def schedule(promotion: ParlayBoost) -> str:
    """A parlay boost's schedule: 5% on 2 legs, 10% on 3, 20% on 4 or more."""
    steps = promotion.schedule
    parts = []
    for index, (legs, boost) in enumerate(steps):
        count = f"{legs} or more" if index == len(steps) - 1 else f"{legs}"
        parts.append(f"{boost:g}% on {count}{' legs' if index == 0 else ''}")
    return ", ".join(parts)


def _cap(max_extra: float | None) -> str:
    return "" if max_extra is None else f", extra winnings up to {money(max_extra)}"


def limits(promotion: AnyPromotion) -> list[str]:
    """The limits entered with the promotion, which the optimizer keeps to."""
    parts = []
    # A parlay's odds limits are its whole price, and the report says so.
    whole = _whole(promotion)
    priced = f"{whole} at" if whole else "odds of"
    if promotion.min_odds is not None:
        parts.append(f"{priced} {promotion.min_odds:+g} or longer")
    if promotion.max_odds is not None:
        parts.append(f"{priced} {promotion.max_odds:+g} or shorter")
    if isinstance(promotion, ParlayBoost | ParlayInsurance) and promotion.min_leg_odds is not None:
        parts.append(f"each leg {promotion.min_leg_odds:+g} or longer")
    parts += _parlays_taken(promotion)
    if promotion.futures:
        parts.append(f"a futures bet on who wins {', '.join(promotion.sports)}")
    elif promotion.markets != type(promotion).model_fields["markets"].default:
        # An Early Win is on moneylines alone, as its kind says, and a King of the Court reads
        # one market, so neither lists it.
        parts.append(f"markets: {', '.join(promotion.markets)}")
    if promotion.games:
        named = "outcomes" if promotion.futures else "games"
        parts.append(f"{named} with: {', '.join(promotion.games)}")
    if window := _kickoff_window(promotion):
        parts.append(window)
    if sports := _sports_limit(promotion):
        parts.append(sports)
    return parts


def _sports_limit(promotion: AnyPromotion) -> str | None:
    """The sports a promotion is for, as a limit to list: more than one, or one other than
    its kind's own, the NFL, or the NBA for an Early Win or a King of the Court. So a boost for
    college games alone says so, and an Early Win says which sport decides whether it is valued
    at all.
    """
    if promotion.futures:
        return None
    if len(promotion.sports) > 1:
        return f"sports: {', '.join(promotion.sports)}"
    if promotion.sports != (type(promotion).model_fields["sport"].default,):
        return f"sport: {promotion.sports[0]}"
    return None


def _parlays_taken(promotion: AnyPromotion) -> list[str]:
    """Which parlays a boost takes, as limits to list: none of them for one that takes any
    parlay of the usual kinds."""
    if not isinstance(promotion, ParlayBoost | ProfitBoost):
        return []
    parts = []
    if promotion.parlay_type != "any":
        parts.append(PARLAY_TYPES[promotion.parlay_type])
    if promotion.sgp_plus:
        parts.append(f"{sgp_plus.NAMES[promotion.book]} taken too")
    return parts


# How `limits` names a parlay type other than "any".
PARLAY_TYPES = {
    "same_game": "same-game parlays only",
    "across_games": "parlays across games only, no same-game parlays",
}


def _whole(promotion: AnyPromotion) -> str | None:
    """What a promotion's odds limits are the price of, when it takes parlays."""
    if isinstance(promotion, ParlayBoost | ParlayInsurance):
        return "the whole parlay"
    if isinstance(promotion, ProfitBoost) and promotion.parlays:
        return "the whole bet, single or parlay,"
    return None


def _edge(moment: datetime, whole_day: time) -> str:
    """One end of a kickoff window: the day alone when it was given as a day."""
    local = moment.astimezone(PENNSYLVANIA)
    if local.time().replace(microsecond=0) == whole_day:
        return f"{local:%a %b} {local.day}"
    return when(local, PENNSYLVANIA)


def _kickoff_window(promotion: AnyPromotion) -> str | None:
    """The days the promotion's games must kick off in, as a limit to list. Eastern time."""
    first, last = promotion.kickoff_from, promotion.kickoff_to
    if first is None and last is None:
        return None
    start = _edge(first, time.min) if first else None
    end = _edge(last, END_OF_DAY) if last else None
    if start and start == end:
        # Both ends are the same day, each given as a day.
        return f"games that kick off on {start}"
    if start and end:
        return f"games that kick off from {start} to {end}"
    return f"games that kick off from {start}" if start else f"games that kick off by {end}"


def _heading(promotion: AnyPromotion, now: datetime) -> list[str]:
    expires = (
        f"Expires {when(promotion.expires, now.tzinfo, now)}" if promotion.expires else "No expiry"
    )
    lines = [f"{promotion.name}: {describe(promotion)}", f"  {expires}"]
    if entered := limits(promotion):
        lines.append(f"  Limits: {'; '.join(entered)}")
    if promotion.terms:
        lines.append(f"  Terms: {promotion.terms}")
    return [kept_under(line) for line in lines]


def kept_under(line: str) -> str:
    """A line with what was typed in it, such as a promotion's terms, and every line break
    typed there kept beneath the line: each line after the first is indented under it, and a
    blank one is left out.

    Without it, a second line of the terms would start at the margin, where the terminal
    and the page both take it for the start of another promotion.
    """
    indent = len(line) - len(line.lstrip(" "))
    parts = [part.strip() for part in line.splitlines() if part.strip()]
    if not parts:
        return line
    first, *rest = parts
    return "\n".join([" " * indent + first, *(" " * (indent + 2) + part for part in rest)])


def _leg_lines(leg: Leg, now: datetime) -> list[str]:
    chance = leg.chance
    books = "1 book" if chance.books == 1 else f"{chance.books} books"
    if_not = " if it is not a push" if leg.push is not None else ""
    lines = [
        f"    {pick(leg)}",
        f"      {game(leg, now.tzinfo, now)}",
        (
            f"      Fair chance {chance.probability:.1%} from {books}{if_not}. "
            f"Price seen {age(now - leg.updated)} ago."
        ),
    ]
    if chance.books < TRUSTED_BOOKS:
        lines.append(
            f"      Only {books} price{'s' if chance.books == 1 else ''} this line, so its fair "
            "chance is a rough estimate, and so is the value worked out from it."
        )
    if chance.estimated:
        lines.append(f"      {_estimated(chance)}")
    return lines


def _play_push(promotion: AnyPromotion, leg: Leg) -> list[str]:
    """For a play on a line whose chance of a push is known: that chance, what comes back, and
    what the push leaves of the bet. Where it is not known, the optimizer's remark says that
    the value leaves it out."""
    if leg.push is None:
        return []
    counted = (
        "a push leaves the expected value as it is"
        if isinstance(promotion, DepositMatch)
        else "the expected value counts that"
    )
    return [
        f"      {landing(leg)}, which is a push: {_comes_back(promotion)}. "
        f"{landed(leg.push, leg)} So it wins {leg.win_chance:.1%} of the time and loses "
        f"{leg.lose_chance:.1%}, and {counted}."
    ]


def _comes_back(promotion: AnyPromotion) -> str:
    """What a single bet that pushes returns, and what becomes of its promotion, as its value
    counts them. How the books' own terms have it was not read, so each is the careful
    reading: see ROADMAP.md, Phase 5."""
    match promotion:
        case BonusBet():
            return (
                "the bonus bet comes back as one, counted at "
                f"{DEFAULT_BONUS_BET_VALUE:g}% of its face value"
            )
        case DepositMatch():
            return "the stake comes back and is counted as not wagered, so the bet is made again"
        case BetAndGet() | KingOfTheCourt():
            return "the stake comes back, and no reward is counted"
        case NoSweat():
            used = "the no-sweat"
        case BoostedPrice():
            used = "the boosted price"
        case _:
            used = "the boost"
    return f"the stake comes back, and {used} is counted as used up"


def _early_win_lines(promotion: AnyPromotion, leg: Leg) -> list[str]:
    """For an Early Win: how often the team leads by the margin and loses, from the fitted
    model, and so how often the bet is paid. A play on a long underdog says, beside it, that
    the figure may be high."""
    if not isinstance(promotion, EarlyWin):
        return []
    extra = lead_and_lose(promotion, leg)
    lines = [
        f"      Up by {promotion.margin} and still lost: {extra:.1%} at this chance, from a "
        f"model fitted on {GAMES_MEASURED:,} NBA regular-season games. Paid as a win "
        f"{leg.probability + extra:.1%} of the time."
    ]
    if leg.probability < LONG_UNDERDOG:
        caution = EARLY_WIN_LONG_UNDERDOG
        if leg.probability < TENTH:
            caution += f" {EARLY_WIN_FEW_MEASURED}"
        lines.append(f"      {caution}")
    return lines


def _contender_lines(recommendation: Recommendation) -> list[str]:
    """For a King of the Court: who could lead the night, what a share then is likely to be,
    and the cheapest bet that qualifies on each."""
    promotion = recommendation.promotion
    if not isinstance(promotion, KingOfTheCourt) or not recommendation.contenders:
        return []
    lines = [
        f"  Who could lead the night, if {promotion.entrants:,} people enter and back each player "
        "as often as he leads:"
    ]
    prop = PROP_NAMES[POINTS_REBOUNDS_ASSISTS]
    for each in recommendation.contenders:
        leads = (
            f"    {each.player}: leads {each.chance:.1%} of the time, for a share of about "
            f"{money(each.share)}."
        )
        if not each.listed:
            book = BOOK_NAMES[promotion.book]
            bet = f"{book} has no {prop} line on him yet, but another prop may fit."
        elif each.leg is None:
            bet = f"No {prop} bet on him fits and can be valued, but another prop may fit."
        else:
            bet = f"Cheapest bet: {_side(each.leg)}, which {_makes_or_costs(each.bet_value)}."
        lines.append(f"{leads} {bet}")
    lines.append(
        f"  Players under {LOWEST_CHANCE:.1%} are left out: how many people back one is not known."
    )
    return lines


def _side(leg: Leg) -> str:
    """A prop's side, line and price, for a line that has named its player."""
    return f"{leg.outcome.name} {leg.outcome.point or 0.0:g} {american(leg.price)}"


def _makes_or_costs(value: float) -> str:
    """What a bet is worth on average by itself, in words."""
    what = "makes" if round(value, 2) > 0.0 else "costs"
    return f"{what} {money(abs(value))} on average"


def _estimated(chance: FairChance) -> str:
    """What to say of a fair chance that rests, in part or in whole, on lines a book has with one
    side, or with a side twice."""
    if chance.books == 1:
        who = "It does not price each side once"
    elif chance.estimated == chance.books:
        who = "None of them prices each side of it once"
    elif chance.estimated == 1:
        who = "1 of them does not price each side of it once"
    else:
        who = f"{chance.estimated} of them do not price each side of it once"
    return (
        f"{who}, so the margin on the nearest line that book prices in full was taken out of its "
        f"price. Where that could be checked it was about {TYPICAL_ESTIMATE_MISS:g} points out on "
        "average, and a little high."
    )


def _over_the_rules(
    what: str, amount: float, standing: Standing | None, after: str = ""
) -> list[str]:
    """A line for a stake of the owner's own money that is more than the rules allow.

    The stake is shown as it is and never cut down: a smaller hedge would not lock the
    profit in, and a promotion's own terms set its stake. `after` says what the standing
    already counts, such as a first bet.
    """
    if standing is None:
        return []
    cap = standing.cap(amount)
    if cap.limited_by is None:
        return []
    return [
        f"    {what} is over your bankroll rules: {after}{cap.limited_by} allows "
        f"{money(cap.amount)}."
    ]


def _hedge_warning(
    promotion: AnyPromotion, option: Option, hedge_stake: float, standing: Standing | None
) -> list[str]:
    """A line for a hedge that is over the rules once the bet it hedges is placed.

    The first bet comes first. When its stake is the owner's own money it is at risk
    before the hedge is placed, so the two together are held to the budget and the loss
    limit. A bonus bet's stake is not the owner's money and takes nothing from either.
    """
    if standing is None or over_many_bets(promotion):
        return []
    if isinstance(promotion, BonusBet):
        return _over_the_rules("This hedge", hedge_stake, standing)
    placed = replace(standing, at_risk=standing.at_risk + option.stake)
    return _over_the_rules("This hedge", hedge_stake, placed, "with the first bet placed, ")


def _stake_warning(promotion: AnyPromotion, option: Option, standing: Standing | None) -> list[str]:
    # A bonus bet is not the owner's money, and a deposit match's wagering is spread over
    # many bets, as a bet-and-get's can be, so none is one stake to hold against the rules.
    if isinstance(promotion, BonusBet) or over_many_bets(promotion):
        return []
    return _over_the_rules("This stake", option.stake, standing)


def over_many_bets(promotion: AnyPromotion) -> bool:
    """Whether the promotion's stake is wagering that may be spread over many bets."""
    return isinstance(promotion, DepositMatch) or (
        isinstance(promotion, BetAndGet) and promotion.over_several_bets
    )


def _stake(promotion: AnyPromotion, option: Option) -> str:
    if isinstance(promotion, BonusBet):
        return f"Stake: the whole {money(option.stake)} bonus bet"
    if over_many_bets(promotion):
        return f"Stake: the {money(option.stake)} of wagering, on bets priced like this one"
    return f"Stake: {money(option.stake)}"


def _settles(promotion: AnyPromotion, option: Option, now: datetime) -> list[str]:
    """When a futures bet's money comes back: not before its competition is decided.

    A bet on a game settles within hours. A futures bet ties its stake up for weeks or
    months, and the bankroll rules count the money on an open bet as held back until then.
    A bonus bet's stake is not the owner's money, so only its winnings wait.
    """
    if not any(leg.market == OUTRIGHTS for leg in option.legs):
        return []
    (leg,) = option.legs
    held = (
        "Until then its winnings wait."
        if isinstance(promotion, BonusBet)
        else "Until then the stake is tied up, and your bankroll rules count it as held back."
    )
    return [
        f"    Settles once the competition is decided, no sooner than "
        f"{when(leg.event.kickoff, now.tzinfo, now)}. {held}"
    ]


def _value(promotion: AnyPromotion, option: Option) -> str:
    text = f"Expected value: {money(option.expected_value)}"
    if isinstance(promotion, BonusBet):
        text += f", which is {option.expected_value / promotion.amount:.0%} of its face value"
    if isinstance(promotion, BetAndGet) and promotion.reward is not None:
        text += f", counting the reward at your own value of {money(promotion.bonus_value)}"
    if isinstance(promotion, KingOfTheCourt):
        text += ", counting the chance of a share of the pool"
    return text


def _unhedged(
    promotion: AnyPromotion, option: Option, now: datetime, standing: Standing | None
) -> list[str]:
    parlay = len(option.legs) > 1
    lines = [f"  {BEST_PARLAY if parlay else BEST_PLAY}"]
    if isinstance(promotion, BoostedPrice):
        # There is one bet and the promotion names it, so nothing was chosen.
        lines = [f"  {BOOSTED_BET}"]
    for leg in option.legs:
        lines += _leg_lines(leg, now)
        lines += _early_win_lines(promotion, leg)
        lines += _leg_push(leg, "it comes out of the parlay") if parlay else []
    if parlay:
        price = parlay_price([leg.price for leg in option.legs])
        chance = parlay_probability([leg.probability for leg in option.legs])
        pushes = any(leg.push is not None for leg in option.legs)
        if_not = " if no leg pushes" if pushes else ""
        lines.append(
            f"    Together {american(price)} before the promotion, fair chance {chance:.1%}{if_not}"
        )
        lines += _parlay_push(promotion, option)
    else:
        lines += _play_push(promotion, option.legs[0])
    lines.append(f"    {_stake(promotion, option)}")
    lines += _stake_warning(promotion, option, standing)
    lines += _settles(promotion, option, now)
    lines.append(f"    {_value(promotion, option)}")
    if option.expected_value <= 0.0:
        lines.append(
            "    Not worth using at these prices: even the best bet loses money on average."
        )
    return lines


def _leg_push(leg: Leg, what: str) -> list[str]:
    """How often a line pushes, for a parlay's leg or a bet that is hedged."""
    if leg.push is None:
        return []
    return [f"      {landing(leg)}, which is a push: {what}. {landed(leg.push, leg)}"]


def _parlay_push(promotion: AnyPromotion, option: Option) -> list[str]:
    """For a parlay with a leg whose chance of a push is known: what the rest are paid once
    one comes out, and that the value counts it."""
    can_push = sum(leg.push is not None for leg in option.legs)
    if not can_push:
        return []
    legs = len(option.legs)
    if isinstance(promotion, ParlayBoost | ProfitBoost):
        kept = _boost_kept(promotion, legs, max(legs - can_push, 1))
    else:
        kept = (
            "and no refund is counted if one of them loses, since the promotion asks for "
            f"{legs} legs"
        )
    every = " If every leg pushes, the stake comes back." if can_push == legs else ""
    return [
        f"    A leg that pushes comes out, and the legs left are paid at their own prices "
        f"multiplied, {kept}.{every} The expected value counts that."
    ]


def _boost_kept(promotion: ParlayBoost | ProfitBoost, legs: int, fewest: int) -> str:
    """The boost a parlay of this many legs keeps once pushes leave it fewer, down to
    `fewest`."""
    left = [(count, boost_at(promotion, count)) for count in range(legs - 1, fewest - 1, -1)]
    boosts = {boost for _, boost in left}
    if boosts == {0.0}:
        return "with no boost, since the promotion gives none for that many legs"
    if boosts == {boost_at(promotion, legs)}:
        return f"with the same {boost_at(promotion, legs):g}% boost"
    each = [
        f"a boost of {boost:g}% for {count} left" if boost else f"no boost for {count} left"
        for count, boost in left
    ]
    first, last = ", ".join(each[:-1]), each[-1]
    return f"with {first} and {last}" if first else f"with {last}"


def _legs_taken(recommendation: Recommendation) -> list[str]:
    """For a boost tried at several numbers of legs: how many to take, and what each was
    worth. A profit boost that takes parlays counts a single as one leg."""
    promotion, option = recommendation.promotion, recommendation.unhedged
    if (
        not recommendation.by_legs
        or option is None
        or not isinstance(promotion, ParlayBoost | ProfitBoost)
    ):
        return []
    taken = len(option.legs)
    fewest, most = recommendation.by_legs[0][0], recommendation.by_legs[-1][0]
    each = []
    for legs, value in recommendation.by_legs:
        none = "no bet fits" if legs == 1 else "no parlay fits"
        worth = none if value is None else money(value)
        each.append(f"{_count(legs)} at {boost_at(promotion, legs):g}%, {worth}")
    return [
        f"    Take {_count(taken)}, for the {boost_at(promotion, taken):g}% boost: of "
        f"{fewest} to {most} legs, it has the highest expected value at these prices.",
        f"    Expected value by number of legs: {'; '.join(each)}.",
    ]


def _count(legs: int) -> str:
    return "a single" if legs == 1 else f"{legs} legs"


def _hedged(recommendation: Recommendation, now: datetime, standing: Standing | None) -> list[str]:
    promotion = recommendation.promotion
    if isinstance(promotion, ParlayBoost | ParlayInsurance):
        return ["  No hedge is worked out for a parlay."]
    option = recommendation.hedged
    if option is None or option.hedge is None or option.hedge_leg is None:
        if recommendation.no_hedge is not None:
            return [f"  {recommendation.no_hedge}"]
        if promotion.hedge_book is None:
            return [f"  {NO_HEDGE_BOOK.format(book=BOOK_NAMES[promotion.book])}"]
        other = BOOK_NAMES[promotion.hedge_book]
        return [f"  No hedge: {other} does not price the other side of a bet that fits."]
    unhedged = recommendation.unhedged
    same = unhedged is not None and unhedged.legs == option.legs
    lines = [f"  {HEDGE_SAME_BET if same else HEDGE_OTHER_BET}"]
    if not same:
        lines += _leg_lines(option.legs[0], now)
        lines += _early_win_lines(promotion, option.legs[0])
        lines += _leg_push(option.legs[0], "the hedge pushes with it")
        lines.append(f"    {_stake(promotion, option)}")
        lines += _stake_warning(promotion, option, standing)
    hedge = option.hedge
    lines.append(
        f"    Hedge: {money(hedge.stake)} on {pick(option.hedge_leg)}. "
        f"Price seen {age(now - option.hedge_leg.updated)} ago."
    )
    lines += _hedge_warning(promotion, option, hedge.stake, standing)
    push = option.legs[0].push
    lines.append(f"    {_locked_in(promotion, hedge, can_push=push is not None)}")
    lines += _not_cash(promotion)
    if push is not None:
        lines.append(
            f"    A push, {push.probability:.1%} of the time, is one on both: "
            f"{_both_come_back(promotion)}."
        )
    lines += _both_paid(promotion, option, option.hedge_leg, hedge)
    return lines


def _both_come_back(promotion: AnyPromotion) -> str:
    """What comes back when a bet and its hedge both push."""
    match promotion:
        case BonusBet():
            return f"the hedge's stake comes back, and {_comes_back(promotion)}"
        case DepositMatch():
            return "both stakes come back, and the two bets are made again"
    return "both stakes come back and nothing is locked in"


def _locked_in(promotion: AnyPromotion, hedge: Hedge, *, can_push: bool) -> str:
    """What a hedge locks in, whichever bet wins.

    An Early Win's hedge also wins when the first bet's team leads by the margin and loses,
    and then both are paid, as the next line says. So the hedge winning alone is the hedge
    winning without that lead, and what it locks in is the least it ends with.
    """
    locked = money(hedge.guaranteed)
    first = f"{money(hedge.profit_if_bet_wins)} if the first bet wins"
    if not isinstance(promotion, EarlyWin):
        if_not = " if it is not a push" if can_push else ""
        return (
            f"Locks in {locked}{if_not}: {first}, {money(hedge.profit_if_hedge_wins)} if the "
            "hedge wins."
        )
    return (
        f"Locks in at least {locked}: {first}, {money(hedge.profit_if_hedge_wins)} if the hedge "
        f"wins without the first bet's team going up by {promotion.margin}."
    )


def _both_paid(promotion: AnyPromotion, option: Option, hedge_leg: Leg, hedge: Hedge) -> list[str]:
    """For an Early Win with a hedge: what both bets pay when the team leads and loses, and
    what it is worth, which says so when it loses money on average."""
    if not isinstance(promotion, EarlyWin):
        return []
    (leg,) = option.legs
    extra = lead_and_lose(promotion, leg)
    lines = [
        f"    If its team goes up by {promotion.margin} and loses, both are paid: "
        f"{money(both_paid(hedge, hedge_leg.price))}, {extra:.1%} of the time. Expected value "
        f"with the hedge: {money(option.expected_value)}."
    ]
    if option.expected_value <= 0.0:
        lines.append(
            "    Not worth using with a hedge at these prices: even the best bet with one loses "
            "money on average."
        )
    return lines


def _not_cash(promotion: AnyPromotion) -> list[str]:
    """For a reward that is not a bonus bet: how much of what a hedge locks in is not cash."""
    if not isinstance(promotion, BetAndGet) or promotion.reward is None:
        return []
    worth = money(promotion.bonus_value)
    if promotion.requires_win:
        return [f"    If the first bet wins, {worth} of it is the reward at your value, not cash."]
    return [f"    {worth} of each figure is the reward at your value, not cash."]


def _same_game(recommendation: Recommendation, now: datetime) -> list[str]:
    """For a parlay boost: same-game parlays to look up, and the price each needs, then any
    SGP+ or SGPx, numbered on from them."""
    if not recommendation.same_game:
        return []
    numbered = list(enumerate(recommendation.same_game, start=1))
    alone = [each for each in numbered if not each[1].others]
    several = [each for each in numbered if each[1].others]
    lines = []
    if alone:
        lines.append(
            "  Same-game parlays to look up in the app: the book sets its own price for these, "
            "which the tool cannot see."
        )
        lines += _numbered(alone, now)
    if several:
        name = sgp_plus.NAMES[recommendation.promotion.book]
        lines.append(
            f"  {name} to look up in the app: a same-game parlay from one game with a leg from "
            "one or more others, all in one bet, whose price the book sets too."
        )
        lines += _numbered(several, now)
        lines.append(
            "    Separate games are unlinked, so the same-game parlay's fair chance and the "
            f"other legs' multiply. {COUNTS_EVERY_LEG}"
        )
    lines += _link_notes(recommendation.same_game)
    if pushing := [
        number
        for number, parlay in enumerate(recommendation.same_game, start=1)
        if _can_push(parlay)
    ]:
        numbers = ", ".join(str(number) for number in pushing[:-1])
        which = f"parlays {numbers} and {pushing[-1]}" if numbers else f"parlay {pushing[0]}"
        lines.append(
            f"    A leg on a whole number, as in {which}, can push, which takes it out of the "
            "parlay and shortens its price. The fair chance and the price worth taking leave "
            "that out."
        )
    if any(parlay.linked for parlay in recommendation.same_game):
        lines += [
            (
                "    A moneyline and a spread from one game are both settled by the final "
                "margin. For one team the fair chance is the less likely leg's, and for the "
                "favourite's moneyline with the underdog's spread it is the chance the "
                "favourite wins by less than the points."
            ),
            *_if_not_combined(recommendation),
        ]
    if any(parlay.linked and parlay.has_prop for parlay in recommendation.same_game):
        lines.append(
            "    Beside a player prop, one team's moneyline and spread count as the less likely "
            "of the two, linked as measured. The favourite winning by less than the points "
            "was found no more linked with the props than not at all, so its chance and "
            "theirs multiply."
        )
    props = [parlay for parlay in recommendation.same_game if parlay.has_prop]
    if props:
        lines.append(
            "    A player prop was measured as linked with its game's total, its sides and the "
            "game's other props, and the fair chance counts that. A book counts it too, so "
            "where the links make the legs likelier together, its price is likely nearer the "
            "one shown with the link counted than the legs multiplied."
        )
    if any(len(parlay.legs) > 2 for parlay in props):  # noqa: PLR2004 - more than a pair
        lines.append(
            "    With three legs or more, the fair chance counts the link of every pair of its "
            "legs at once, which held up on past seasons."
        )
    return lines


# Said beside an SGP+ or SGPx. How a promotion counts its legs was not found in what could be
# read of the books' rules, so the owner chose on 2026-12-28 to count every one.
COUNTS_EVERY_LEG = (
    "Every leg counts towards the number of legs the promotion asks for, whichever game it is "
    "from. The books' rules that could be read do not say so: check that the app shows the "
    "boost before you place one."
)


def _numbered(parlays: Sequence[tuple[int, SameGameParlay]], now: datetime) -> list[str]:
    lines = []
    for number, parlay in parlays:
        lines.append(f"    {number}. {pair_name(parlay)}")
        lines += _parlay_lines(parlay, now)
    return lines


def _if_not_combined(recommendation: Recommendation) -> list[str]:
    """What to do when the app will not put a moneyline and a spread in one parlay.

    A parlay listed without the two will do, and this says which. Failing that, the next
    may do, since an app can refuse one game's and take another's. But a boost on three legs
    or more, in a sport whose player props were not measured, has only one kind of parlay
    from a game: its moneyline, its spread and its total. Then no other of one game listed
    for the sport would do either, so this says so, with what the boost is worth there.
    """
    promotion = recommendation.promotion
    linked: dict[str, list[SameGameParlay]] = {}
    for parlay in recommendation.same_game:
        if parlay.linked and not parlay.others:
            linked.setdefault(parlay.event.sport, []).append(parlay)
    lines = []
    if isinstance(promotion, ParlayBoost) and promotion.boost_for(2) is None:
        for sport in [sport for sport in linked if sport not in PROP_SPORTS]:
            lines.append(_only_three_legs(promotion, sport, linked.pop(sport)))
    # A spread beside another game's moneyline is no such pair: the two are not linked.
    apart = [
        number
        for number, parlay in enumerate(recommendation.same_game, start=1)
        if not parlay.linked
    ]
    if apart:
        first = ", ".join(str(number) for number in apart[:-1])
        which = f"{first} or {apart[-1]}, which do" if first else f"{apart[0]}, which does"
        lines.append(
            "    If the app will not combine a game's moneyline with its spread, try parlay "
            f"{which} not have both from one game."
        )
    elif linked or any(parlay.linked and parlay.others for parlay in recommendation.same_game):
        lines.append("    If the app will not combine a moneyline with a spread, try the next one.")
    return lines


def _only_three_legs(promotion: ParlayBoost, sport: str, parlays: Sequence[SameGameParlay]) -> str:
    """What a boost on three legs or more gets in a sport where every parlay from a game has
    its moneyline beside its spread."""
    where = SPORT_NAMES.get(sport, sport)
    best = max(parlays, key=lambda parlay: parlay.expected_value)
    found = at_likely_price(promotion, best)
    made = "makes" if found.expected_value > 0.0 else "loses"
    name = sgp_plus.NAMES[promotion.book]
    several = (
        ""
        if promotion.sgp_plus
        else f" If the promotion takes {name}, enter that with it and the tool lists those too."
    )
    return (
        f"    In {where} three legs from one game are always its moneyline, its spread and its "
        "total, since no player prop was measured there. The moneyline and the spread count as "
        "two legs but pay about what one does, so three legs pay about what two do: at the "
        f"price expected, the best of these {made} {money(abs(found.expected_value))} on "
        f"average on a {money(found.stake)} stake. If the app will not combine a moneyline with "
        f"a spread, the tool has no other parlay of one game for this boost in {where}: it "
        f"prices none with a player prop there.{several}"
    )


# Where each sport's sides and totals were measured, and the credit its data asks for. The
# NFL's were measured on nflverse's schedules, as the Betting guide credits.
MEASURED_ON = {
    NCAAB: (
        "College basketball was measured on CollegeBasketballData's betting lines, which are "
        "of unknown timing: they may not be the closing lines. Data provided by "
        "CollegeBasketballData.com."
    ),
    NCAAF: (
        "College football was measured on CollegeFootballData's betting lines, which are of "
        "unknown timing: they may not be the closing lines. Data provided by "
        "CollegeFootballData.com."
    ),
    NBA: (
        "The NBA was measured without past spreads and totals, a weaker way than the other "
        "sports had: each game's spread was worked out from its closing win chance, and its "
        "total from the two teams' other games that season. A link would look a little smaller "
        "that way than it is. On the NFL and the college sports, whose lines are known, it came "
        "close to what the lines gave. Only regular-season games were measured, and a playoff "
        f"game is counted the same. Closing win chances from {BET_BETTER}"
    ),
}
# What else the measurement found in each sport outside the NFL, said beside its parlays:
# where the data lean from the links counted, and which parlays are listed for it, as the
# bands of `SIDE_TOTAL_LINKS` lean.
FOUND = {
    NCAAB: (
        "On every season, though, a favourite giving more than 5 points and up to 15 "
        "covered or won with the over a little less often than unlinked, and one giving more "
        "than 20 a little more often. Apart from the win counted above, neither is counted: "
        "from 5 to 15 the later seasons agreed, but the earlier fits were within two errors of "
        "unlinked, and past 20 the later seasons did not agree. So there a side goes with the "
        "total only the way the data lean, and at the unlinked chance it may be a little low "
        "but not high: from 5 to 15 points the favourite's side with the under or the "
        "underdog's with the over, and past 20 the favourite's with the over or the "
        "underdog's with the under. The favourite winning by less than the points does not go "
        "with the total there: which way it leans turns on how winning and covering each go "
        "with the total, which were not measured closely enough to say."
    ),
    NCAAF: (
        "Where the favourite gives more than 21 points, only its spread with the over, or the "
        "underdog's with the under, is listed, and a moneyline only as the favourite's, beside "
        "its spread with the over: the link was measured on games between two FBS teams, a "
        "game with a team from outside FBS, which the tool cannot tell apart, was linked more "
        "strongly, and an upset did not go with the total as the link says. A favourite "
        "giving more than 14 points and up to 21 covered with the over a little more often "
        "than unlinked on every season too, and the later seasons agreed, but the earlier fit "
        "was within two errors of unlinked, so it is not counted. So there only its side with "
        "the over, or the underdog's with the under, is listed, at the unlinked chance, which "
        "may be a little low but not high. Past 14 points the favourite winning by less than "
        "the points does not go with the total."
    ),
    NBA: (
        "Over all five seasons together, though, the favourite won with the over a little "
        "more often than unlinked. The later seasons agreed, but the earlier fit was within "
        "two errors of unlinked, so it is not counted. Covering a spread went the same way, by "
        "too little to tell from unlinked. So a side goes with the total only as the "
        "favourite's with the over or the underdog's with the under, at the unlinked chance, "
        "which is likelier to be a little low than high."
    ),
}
# Why the favourite's moneyline with the underdog's spread is not listed in a sport.
NO_NARROW_WIN = {NBA: "that could not be checked without past spreads"}


def _narrow_note(sport: str) -> str:
    """What a narrow win is counted at in a sport where past games had it come in less often
    than the two legs' chances said, said beside one counted so."""
    cut = next(band for band in NARROW_WINS[sport] if band.share < 1.0)
    return (
        f"In {SPORT_NAMES.get(sport, sport)}, where the favourite gives {cut.top:g} points or "
        "fewer, its moneyline with the underdog's spread is counted at "
        f"{cut.share:.0%} of the chance the two legs' own chances give: on past games the "
        "favourite won by less than the points that much less often. The price to expect "
        "leaves that out, since a book need not count it."
    )


def _link_notes(parlays: Sequence[SameGameParlay]) -> list[str]:
    """For each sport among the parlays, in the order they come, how a game's sides and
    total were found to go together, for its parlays without a prop, and where that was
    measured."""
    lines = []
    for sport in dict.fromkeys(parlay.event.sport for parlay in parlays):
        mine = [parlay for parlay in parlays if parlay.event.sport == sport]
        plain = [parlay for parlay in mine if not parlay.has_prop]
        where = SPORT_NAMES.get(sport, sport)
        unlinked, beyond = _unlinked(sport)
        said = None
        if any(len(parlay.legs) > 2 for parlay in plain):  # noqa: PLR2004 - three legs
            said = (
                f"In {where} a game's margin and its total {unlinked} the chance of the sides "
                f"and the chance of the total multiply.{beyond}"
            )
        elif any(not parlay.linked for parlay in plain):
            # With a prop listed beside them, it says which parlays it means.
            multiplied = (
                "a side with the total has a fair chance of the two legs' chances multiplied"
                if any(parlay.has_prop or parlay.others for parlay in mine)
                else "each fair chance is the two legs' chances multiplied"
            )
            said = f"In {where} a game's side and its total {unlinked} {multiplied}.{beyond}"
        if said is not None:
            # What else was found for the side with the total follows it.
            lines += [f"    {said}", *([f"    {FOUND[sport]}"] if sport in FOUND else [])]
        if any(parlay.share < 1.0 for parlay in mine):
            lines.append(f"    {_narrow_note(sport)}")
        if sport not in NARROW_WINS:
            lines.append(
                f"    In {where} the favourite's moneyline with the underdog's spread is not "
                f"listed: {NO_NARROW_WIN[sport]}."
            )
        if sport in MEASURED_ON:
            lines.append(f"    {MEASURED_ON[sport]}")
    return lines


def _unlinked(sport: str) -> tuple[str, str]:
    """How a sport's margin and total were measured, as the notes say it, and the link
    counted past the points where they are unlinked, if any.

    A sport's bands of the spread are unlinked throughout, or unlinked but for a team
    winning in one of them, as college basketball's are, or unlinked up to some number of
    points and linked past it, as college football's are. The NFL's were measured near 0,
    and the other sports' are 0 where no link held up, fitted on earlier seasons and
    checked on later ones. The link in or past them is said even when no parlay listed is
    there, since what else was found there (`FOUND`) follows it.
    """
    bands = SIDE_TOTAL_LINKS[sport]
    for below, band in pairwise(bands):
        if band.winning is not None:
            # The one band with a link for winning alone.
            where = (
                f"where the favourite gives more than {below.top:g} points and up to {band.top:g}"
            )
            return (
                f"are counted as unlinked, except for a team winning {where}, since no other "
                "link between them held up, fitted on earlier seasons and checked on later "
                "ones, so otherwise",
                f" There the favourite winning went with the under, a link of {band.winning:+.2f}, "
                "which the fair chance counts.",
            )
    tops = [band.top for band in bands if not band.link]
    if len(tops) == len(bands):
        if sport == NFL:
            return "were measured as unlinked, so", ""
        return (
            "are counted as unlinked, since no link between them held up, fitted on earlier "
            "seasons and checked on later ones, so",
            "",
        )
    top = max(tops)
    unlinked = (
        f"are counted as unlinked where the favourite gives {top:g} points or fewer, since no "
        "link held up there, fitted on earlier seasons and checked on later ones, so there"
    )
    link = next(band.link for band in bands if band.top > top)
    return (
        unlinked,
        f" Where it gives more, its covering went with the over, a link of {link:+.2f}, which "
        "the fair chance counts.",
    )


# Each player prop market on the Pennsylvania markets list, as it is read out. The NFL's are
# those a same-game parlay pairs, and an SGP+ can take any of them from another game.
PROP_NAMES = {
    "player_pass_yds": "passing yards",
    "player_pass_attempts": "pass attempts",
    "player_pass_completions": "completions",
    "player_pass_tds": "passing touchdowns",
    "player_rush_yds": "rushing yards",
    "player_rush_attempts": "rushing attempts",
    "player_reception_yds": "receiving yards",
    "player_receptions": "receptions",
    "player_anytime_td": "anytime touchdown",
    "player_points": "points",
    "player_rebounds": "rebounds",
    "player_assists": "assists",
    "player_threes": "threes",
    "player_points_rebounds_assists": "points, rebounds and assists",
    "player_goal_scorer_anytime": "anytime goal scorer",
}


def _can_push(parlay: SameGameParlay) -> bool:
    """Whether a leg of the parlay is on a whole number, which the result can land on. A
    moneyline with a spread on one is never listed, but a spread or a total on one with the
    other is."""
    return any(
        leg.outcome.point is not None and leg.outcome.point.is_integer() for leg in parlay.every_leg
    )


def pair_name(parlay: SameGameParlay) -> str:
    """The parlay as it would be read out: Chiefs -3.5 + Over 47.5, or Over 47.5 + Pat Passer
    passing yards: Over 265.5. A total from another game says which game it is in."""
    return " + ".join([_own_legs(parlay), *(_from_another_game(leg) for leg in parlay.others)])


def _own_legs(parlay: SameGameParlay) -> str:
    return " + ".join(_named(leg) for leg in parlay.legs)


def _from_another_game(leg: Leg) -> str:
    named = _named(leg)
    return f"{named} in {_teams(leg.event)}" if family(leg.market) == TOTALS else named


def _teams(event: Event) -> str:
    return f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"


def _named(leg: Leg) -> str:
    """A leg without its price or its book, and for a prop with its market's name, so that a
    player's assists and rebounds at one number are told apart. A market with no name in
    `PROP_NAMES` is named by The Odds API's key for it."""
    bare = _bare(leg)
    player = leg.outcome.description
    if not player:
        return bare
    market = family(leg.market)
    name = PROP_NAMES.get(market) or market.removeprefix("player_").replace("_", " ")
    return bare.replace(f"{player}:", f"{player} {name}:", 1)


def _parlay_lines(parlay: SameGameParlay, now: datetime, indent: str = "       ") -> list[str]:
    seen = min(leg.updated for leg in parlay.every_leg)
    where = [game(parlay.legs[0], now.tzinfo)]
    if parlay.others:
        # Each game with what is taken in it, as the app has them picked.
        where = [f"{where[0]}: {_own_legs(parlay)}"]
        where += [f"{game(leg, now.tzinfo)}: {_named(leg)}" for leg in parlay.others]
    apart = f"Apart, the legs make {american(parlay.separate_price)}"
    if parlay.linked:
        # The book prices linked legs as one, nowhere near what they multiply to.
        apart += (
            f", but they move together, so expect a price nearer {american(parlay.likely_price)}"
        )
    elif (parlay.has_prop or parlay.link) and american(parlay.likely_price) != american(
        parlay.separate_price
    ):
        apart += f", or about {american(parlay.likely_price)} with their link counted"
    return [
        *(f"{indent}{line}" for line in where),
        (
            f"{indent}Fair chance {parlay.probability:.1%}. {apart}. Worth taking at "
            f"{at_least(parlay.break_even)} or longer. Prices seen {age(now - seen)} ago."
        ),
    ]


def how_to_check(recommendation: Recommendation) -> list[str]:
    """The command that checks the price the book offers for one of the same-game parlays."""
    if not recommendation.same_game:
        return []
    name = quoted(recommendation.promotion.name)
    last = len(recommendation.same_game)
    numbers = "1" if last == 1 else f"1 to {last}"
    return [
        f"    To check the price the app offers for parlay {numbers}, with N its number and "
        "ODDS the price in American odds, such as +250:",
        f"      uv run sportstools promos --promotion {name} --same-game N --price ODDS",
    ]


def check_lines(
    found: SameGameCheck,
    promotion: ParlayBoost,
    now: datetime,
    standing: Standing | None = None,
) -> list[str]:
    """What a price offered for a same-game parlay is worth with the boost.

    A stake over the bankroll rules is marked as the report's other bets are. Whether the
    price is worth taking is said all the same, since it is of the price and not the stake.
    """
    parlay = found.parlay
    lines = [
        kept_under(f"{promotion.name}: {describe(promotion)}"),
        f"  {pair_name(parlay)}, offered at {american(found.price)}",
        *_parlay_lines(parlay, now, "    "),
    ]
    if _can_push(parlay):
        lines.append(f"    {PARLAY_PUSH}")
    if parlay.event.sport in MEASURED_ON:
        # The fair chance rests on that sport's lines, so this says so, as the list does.
        lines.append(f"    {MEASURED_ON[parlay.event.sport]}")
    if parlay.share < 1.0:
        lines.append(f"    {_narrow_note(parlay.event.sport)}")
    if parlay.others:
        lines.append(f"    {COUNTS_EVERY_LEG}")
    if not found.qualifies:
        lines.append(
            f"  {american(found.price)} is outside this promotion's odds limits, so the boost "
            "would not apply."
        )
        return lines
    boost = boost_for(promotion, parlay)
    lines += [
        f"  Stake: {money(found.stake)}, with the {boost:g}% boost",
        *_over_the_rules("This stake", found.stake, standing),
        f"  Expected value: {money(found.expected_value)}",
    ]
    if found.worth_taking:
        lines.append("  Worth taking at this price.")
    else:
        lines.append(
            f"  Not worth taking: the price is shorter than {at_least(parlay.break_even)}, so "
            "it loses money on average even with the boost."
        )
    return lines


LOG_IT = "If you place it, log it with:"
# Said in its place of a bet in more than one sport. The command can name only one, and leaves
# the legs to `bets leg`. Until they are matched, `exposure` misses an NFL leg of a bet logged
# under another sport, and reads a college team's name in one logged under the NFL as an NFL
# team's.
LOG_IT_ON_THE_PAGE = (
    "It has legs in more than one sport. If you place it, log it with Log this bet on the "
    "Promotions page, which matches each leg to its game and sport. This command puts the "
    "whole bet in one sport, so exposure can have its games wrong until each leg is matched "
    "with `sportstools bets leg`, giving --sport for a leg in another sport:"
)


def how_to_log(parlay: SameGameParlay) -> str:
    """What to say before `log_command`."""
    sports = {event.sport for event in parlay.events}
    return LOG_IT if len(sports) == 1 else LOG_IT_ON_THE_PAGE


def log_command(found: SameGameCheck, promotion: ParlayBoost) -> str:
    """The command that logs a same-game parlay once it is placed at the price checked."""
    parlay = found.parlay
    event = parlay.event
    teams = " + ".join(_teams(each) for each in parlay.events)
    kickoff = _first_kickoff(parlay).astimezone(PENNSYLVANIA).replace(tzinfo=None)
    words = [
        "uv run sportstools bets add",
        f"--book {promotion.book}",
        f"--event {quoted(teams)}",
        f"--kickoff {kickoff.isoformat(timespec='minutes')}",
        "--market parlay",
        f"--legs {len(parlay.every_leg)}",
        f"--pick {quoted(pair_name(parlay))}",
        f"--odds {american(found.price)}",
        f"--boost {boost_for(promotion, parlay):g}",
    ]
    if promotion.max_extra is not None:
        words.append(f"--boost-cap {promotion.max_extra:g}")
    words.append(f"--stake {found.stake:.2f}")
    if event.sport != NFL:
        # The log takes a bet for the NFL unless told otherwise.
        words.append(f"--sport {quoted(event.sport)}")
    words.append(f"--note {quoted(same_game_note(promotion.name))}")
    return " ".join(words)


def _first_kickoff(parlay: SameGameParlay) -> datetime:
    """When the first of its games kicks off, by which the bet has to be placed."""
    return min(event.kickoff for event in parlay.events)


def same_game_note(promotion: str) -> str:
    """What the log notes beside a same-game parlay. It names the promotion, since two at one
    book can list the same parlay, each with a boost of its own."""
    return f"same-game parlay for {' '.join(promotion.split())}"


def log_values(found: SameGameCheck, promotion: ParlayBoost) -> dict[str, object]:
    """The bet `log_command` logs, as the bet log's fields, with its legs matched.

    The page logs it without the command line, and it knows each leg's game, so the legs
    go in at once: the log then knows which are on one game, and that the bet gets no closing
    price for it.
    """
    parlay = found.parlay
    event = parlay.event
    return {
        "book": promotion.book,
        "sport": event.sport,
        "event": " + ".join(_teams(each) for each in parlay.events),
        # The command gives the kickoff to the minute, so the page does too.
        "kickoff": _first_kickoff(parlay).astimezone(PENNSYLVANIA).replace(second=0, microsecond=0),
        "market": "parlay",
        "leg_count": len(parlay.every_leg),
        "legs": [
            {
                "event": _teams(leg.event),
                "event_id": leg.event.event_id,
                "kickoff": leg.event.kickoff,
                "market": leg.market,
                "selection": leg.outcome.name,
                "player": leg.outcome.description,
                "point": leg.outcome.point,
            }
            # A leg in another sport than the bet's says which.
            | ({} if leg.event.sport == event.sport else {"sport": leg.event.sport})
            for leg in parlay.every_leg
        ],
        "selection": pair_name(parlay),
        "odds": float(american_from_decimal(found.price)),
        "boost": boost_for(promotion, parlay) or None,
        "boost_cap": promotion.max_extra,
        "stake": round(found.stake, 2),
        "notes": same_game_note(promotion.name),
    }


def _bare(leg: Leg) -> str:
    """A leg without its price or its book: Chiefs -3.5, Over 47.5."""
    return pick(leg).rsplit(" at ", 1)[0].rsplit(" ", 1)[0]


def _section(
    recommendation: Recommendation,
    now: datetime,
    standing: Standing | None,
    commands: bool = False,
) -> str:
    lines = _heading(recommendation.promotion, now)
    said = recommendation.remarks
    if recommendation.unhedged is None:
        # A promotion that says why it has no play says it in place of the usual line.
        lines += [f"  {remark}" for remark in said] or [f"  {NO_FIT}"]
    else:
        lines += _unhedged(recommendation.promotion, recommendation.unhedged, now, standing)
        lines += _legs_taken(recommendation)
        lines += [f"    {remark}" for remark in said]
        lines += _hedged(recommendation, now, standing)
    lines += _contender_lines(recommendation)
    lines += _same_game(recommendation, now)
    if commands:
        lines += how_to_check(recommendation)
    return "\n".join(lines)


# PowerShell ends a single quote at a curly apostrophe as well.
_APOSTROPHES = "'\u2018\u2019\u201a\u201b"

# What is not itself between double quotes: what starts a variable or a command, a closing quote,
# and a backslash that is before another or at the end.
_READ_IN_QUOTES = re.compile(r'["$`!\u201c\u201d\u201e]|\\\\|\\$')


def quoted(text: str) -> str:
    """Text as one word of a command, for PowerShell as well as for a Unix shell.

    Both take single quotes, but each writes an apostrophe inside them its own way. So text
    with one goes in double quotes, unless it has a character that either shell reads there.
    """
    apostrophe = any(mark in text for mark in _APOSTROPHES)
    if apostrophe and not _READ_IN_QUOTES.search(text):
        return f'"{text}"'
    return shlex.quote(text)


def spent_note(spent: Spent) -> str:
    """What the report's own read used."""
    if spent.credits == 0 and (spent.asked or not spent.read):
        return "This read used no credits of The Odds API."
    if spent.credits == 0:
        return "This read used no credits: every price was reused from the last ten minutes."
    count = "1 credit" if spent.credits == 1 else f"{spent.credits} credits"
    return f"This read used {count if spent.exact else 'at most ' + count} of The Odds API."


def render_cost(sport_wide: int, games: int, one_game: int) -> str:
    """What reading the prices would cost, before a credit is spent.

    `sport_wide` is the reads of every game of a sport at once, and `one_game` the reads
    of `games` games one at a time, leaving out what is kept from the last ten minutes.
    Each is the most it can cost, as a game is charged only for the markets its books
    offer.
    """
    total = sport_wide + one_game
    if total == 0:
        return "Reading the prices these promotions need costs no credits of The Odds API now."
    lines = [
        f"Reading the prices these promotions need costs at most {_credits(total)} of The Odds API:"
    ]
    lines.append(f"  {_credits(sport_wide)} for the main markets of every game at once")
    count = "1 game" if games == 1 else f"{games} games"
    lines.append(
        f"  {_credits(one_game)} for {count} read one at a time, for player props, alternate "
        "lines or a boosted price"
    )
    lines.append(
        "Prices read in the last ten minutes are reused at no cost and are not counted here, "
        "unless --refresh is given."
    )
    return "\n".join(lines)


def over_the_cap(one_game: int, cap: int) -> str:
    """Why nothing was read: the games read one at a time would cost more than allowed."""
    return (
        f"Nothing was read: the games read one at a time could cost {_credits(one_game)}, "
        f"more than the {_credits(cap)} allowed. Name fewer games or markets in the "
        f"promotion, or allow it with --max-credits {one_game}."
    )


def _credits(count: int) -> str:
    return "1 credit" if count == 1 else f"{count} credits"


def usage_note(usage: Usage, zone: tzinfo | None) -> str:
    left = "an unknown number of" if usage.remaining is None else f"{usage.remaining:,}"
    return (
        f"Prices come from The Odds API, which reported {left} credits left this month "
        f"at {when(usage.as_of, zone)}."
    )


def title(report: PromoReport) -> str:
    now = report.generated
    return f"Promotions at {when(now, now.tzinfo)}"


def sections(report: PromoReport, commands: bool = False) -> list[str]:
    """Each promotion's best use, as the lines the terminal shows for it.

    With `commands`, a promotion with same-game parlays to look up also says how to check
    the price offered for one, which only the terminal can do.
    """
    return [
        _section(recommendation, report.generated, report.standing, commands)
        for recommendation in report.recommendations
    ]


def remarks(report: PromoReport) -> list[str]:
    """What the report says beside the promotions: that none is active, that no push could be
    counted, and which expired."""
    found = []
    if not report.recommendations:
        found.append("No promotion in the file is active.")
    if (left_out := _push_error(report)) is not None:
        found.append(left_out)
    return found + expiry_remarks(report.removed, report.expired)


def _push_error(report: PromoReport) -> str | None:
    """Why no whole-number line has the chance of a push counted, when a play is on one that
    would have."""
    missed = any(
        leg.push is None and measured(leg.event.sport, family(leg.market), leg.outcome.point)
        for leg in _played(report)
    )
    if report.push_error is None or not missed:
        return None
    return (
        f"The chance of a push could not be worked out ({report.push_error}), so no expected "
        "value on a whole-number line counts it."
    )


def _played(report: PromoReport) -> list[Leg]:
    """Every leg of a play the report recommends, with a hedge or without."""
    return [
        leg
        for recommendation in report.recommendations
        for option in (recommendation.unhedged, recommendation.hedged)
        if option is not None
        for leg in option.legs
    ]


def expiry_remarks(
    removed: Sequence[AnyPromotion], expired: Sequence[AnyPromotion] = ()
) -> list[str]:
    """Which promotions were over: taken out of the file, or left out of the report."""
    found = []
    if removed:
        found.append(f"Expired and removed from the promotions file: {_names(removed)}")
    if expired:
        found.append(f"Expired and left out: {_names(expired)}")
    return found


def _names(promotions: Sequence[AnyPromotion]) -> str:
    return ", ".join(promotion.name for promotion in promotions)


def footnotes(report: PromoReport) -> list[str]:
    """The notes under the recommendations. None when there is nothing to recommend."""
    if not report.recommendations:
        return []
    notes = list(NOTES)
    if any(
        isinstance(recommendation.promotion, EarlyWin) and recommendation.unhedged is not None
        for recommendation in report.recommendations
    ):
        notes.append(EARLY_WIN_NOTE)
    if any(recommendation.contenders for recommendation in report.recommendations):
        notes.append(KING_NOTE)
    if any(leg.push is not None for leg in _played(report)):
        notes.append(RESULTS_NOTE)
    if report.spent is not None:
        notes.append(spent_note(report.spent))
    if report.usage is not None:
        notes.append(usage_note(report.usage, report.generated.tzinfo))
    return notes


def render_text(report: PromoReport) -> str:
    """The report for the terminal."""
    parts = [title(report), *sections(report, commands=True), *remarks(report)]
    if notes := footnotes(report):
        parts.append("\n".join(notes))
    return "\n\n".join(parts)


def listing(promotions: Sequence[AnyPromotion], now: datetime) -> list[str]:
    """Each promotion as the tool read it, without any prices."""
    found = []
    for promotion in promotions:
        lines = _heading(promotion, now)
        if not promotion.active(now):
            lines.append("  Expired: it is left out of the recommendations.")
        found.append("\n".join(lines))
    return found


def render_list(
    promotions: Sequence[AnyPromotion], now: datetime, removed: Sequence[AnyPromotion] = ()
) -> str:
    """The promotions in the file as the tool read them, without any prices."""
    parts = listing(promotions, now) or ["The promotions file has no promotions."]
    return "\n\n".join(parts + expiry_remarks(removed))
