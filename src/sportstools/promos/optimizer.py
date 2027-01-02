"""The best current use of each promotion: which bet, how much, and what it is worth.

Every outcome the promotion's book prices, inside the promotion's limits, is a candidate.
Each is valued with its fair chance, which is the consensus of the books read. The
recommendation is the candidate with the highest expected value, and, where the book its
hedges go to prices the opposite side, the candidate that locks in the most with a hedge
there. The two can be different bets. A promotion at BetMGM has no hedge: see `HEDGE_BOOKS`.
Nor has a moneyline that prices a draw at either book, as a draw would lose one bet or both.

A bet on a whole-number line can push, which returns the stake. Where the chance of that is
known, as `sportstools.smart_bets.pushes` has it for the NFL's spreads and totals, it is
counted before the candidates are ranked: in a single bet, a hedge at the same number and a
parlay's legs. A spread's chance goes by its game's own spread, so an alternate line far from
that one has its own. Same-game parlays leave it out, since the books reprice those.

A boosted price is the exception: the promotion names its bet and gives its price, so
there is nothing to choose. It is valued against what the books read pay for the same
bet, when any of them prices both of its sides.

Bets are only ever recommended at the owner's books, and, given the Pennsylvania
markets list, only in markets it has at the book for the sport. A hedge is held to the
list at the book it is at. The tool recommends and the owner places every bet by hand.
"""

import math
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import combinations, permutations, product
from typing import NamedTuple

from sportstools.bets.models import LONGEST_ODDS
from sportstools.odds.consensus import (
    MAX_ESTIMATE_GAP,
    BookChance,
    FairChance,
    Selection,
    alternate_line,
    at_two_prices,
    book_chance,
    fair_chances,
    family,
    family_chances,
    has_draw,
    line,
    on_line,
    opposite,
    selection,
)
from sportstools.odds.maths import (
    Hedge,
    MarginMethod,
    american_from_decimal,
    fair_probabilities,
)
from sportstools.odds.models import (
    BOOK_NAMES,
    MONEYLINE,
    OUTRIGHTS,
    SPREADS,
    Event,
    Market,
    Outcome,
)
from sportstools.odds.names import closest, fitting, name_holds, one_spelling
from sportstools.odds.pa_markets import LIST_NAME, PaMarkets
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NFL
from sportstools.promos import early_win, night_leader, sgp_plus, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import (
    DEFAULT_BONUS_BET_VALUE,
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
from sportstools.promos.players import Players
from sportstools.promos.same_game import (
    MEASURED_SPORTS,
    MOST_LEGS,
    PROP_LINKS,
    PROP_SPORTS,
    SameGameParlay,
    candidates,
    covers_prop_sport,
    lists_same_game,
    needs_spread,
)
from sportstools.promos.valuation import Position
from sportstools.smart_bets.pushes import GamePushes, PushLookup

# What a boosted price is told when none of the sport's games is its own.
NO_GAME = (
    "No game that is still to kick off matches this promotion. Check the team's name, the "
    "sport and the days it is for."
)
# When it does not give the day of its game, so that game cannot be told from the next one.
NO_DAY = (
    "No bet is shown until it gives the day of its game, as its team's name fits the next "
    "game too. Add the day in the promotions file, as in kickoff_to = 2026-12-20."
)
# What is said of games read on their own that the odds provider no longer has, with what that
# leaves out. The list they were found in is kept for an hour, as `EVENTS_MAX_AGE` has it.
GAME_GONE = (
    "The odds provider no longer has {games}, which may have been postponed or moved, so {so}. The "
    "list of games is kept for an hour: to look again, read the prices after that, or with "
    "--refresh on the command line."
)
# What that means for a boosted price, with no price on its bet and with some that the read of
# the whole sport brought.
GONE_NO_PRICE = "there is nothing to set the boosted price against"
GONE_CHECK = "make sure it is still to be played before you bet"
# The same of a bet on a game that the promotion has named already, as its props were left out.
GONE_BET = "Make sure that {games} {are} still to be played before you bet."
# When its game is in play.
KICKED_OFF = "Its game has kicked off, so the boosted price can no longer be taken."
# When the game is found and the books read do not show its bet at all.
NOT_FOUND = (
    "None of the books read shows this bet. Check the game, the market, the side, the line "
    "and the spelling of the player's name."
)
# And when they show it, but none prices both of its sides, here or on another line for
# the same player whose margin could be taken out of this one.
ONE_SIDED = (
    "No book read prices both sides of this line, or of another line for the same player "
    "to take its margin from, so there is no fair chance to set the boosted price against."
)
# And when a book does price another line for the player in full, but this one is too far
# from it for an estimate: see `MAX_ESTIMATE_GAP`.
TOO_FAR = (
    "No book read prices both sides of this line. Where a book prices another line for the "
    f"same player in full, this one's price is more than {MAX_ESTIMATE_GAP:g} points of "
    "chance from it, too far out to estimate a fair chance from its margin, so there is no "
    "fair chance to set the boosted price against."
)

# And when the books differ on whether a draw is priced, and its own book's line does not say.
DRAW_AT_SOME = (
    "Some of the books read price this moneyline with a draw and some without, and its own book "
    "does not show which its line is, so there is no fair chance to set the boosted price "
    "against."
)

# The books left out of what a boosted price is set against, for what a draw does there.
DRAW_LEFT_OUT = (
    "Left out, as a draw settles a bet on this moneyline another way there, or may: {books}."
)
# The books whose ordinary price for its bet is not given, as it is there twice.
TWO_PRICES_NOT_COUNTED = "Not counted, as one market there has this bet at two prices: {books}."

# What a promotion is told when nothing fits its limits.
NO_FIT = "No current market fits this promotion's limits."
# What a futures bet says of the names in its `games` that are no outcome's.
NO_OUTCOME = "No book read prices an outcome called {names}. Check the name."
# The longest and the shortest price a recommended bet can have, as decimal odds. The bet log
# refuses odds past -100,000 or +100,000 as a typo (`LONGEST_ODDS`), so a bet past them could
# not be logged once it was placed. The owner chose on 2026-12-25 that the optimizer leaves
# such bets out. How is Claude's: a parlay is held to the longest as to a promotion's own
# `max_odds`, and a leg, a hedge or a boosted price past either is not offered.
LONGEST_PRICE = 1.0 + LONGEST_ODDS / 100.0
SHORTEST_PRICE = 1.0 + 100.0 / LONGEST_ODDS
# What a parlay promotion says when every parlay of the legs it asks for is past the longest.
TOO_LONG_TO_LOG = (
    "Every parlay of {legs} legs here pays more than +100,000, the longest odds the bet log "
    "takes, so none is recommended."
)
# What a boosted price is told when its own odds are past either.
BOOST_PAST_THE_LOG = (
    "Its boosted odds of {odds} are past -100,000 or +100,000, the longest odds the bet log "
    "takes, so it is not recommended."
)
# What it is told in place of that when same-game parlays to look up are all that fits.
ONLY_SAME_GAME = "Only the same-game parlays below fit this promotion's limits."
# And when some of those listed, or all, are SGP+ or SGPx.
ONLY_WITH_SGP_PLUS = "Only the same-game parlays and {name} below fit this promotion's limits."
ONLY_SGP_PLUS = "Only the {name} below fit this promotion's limits."

# What a play on a whole number is told when the chance of a push is not known: a single, a
# parlay with such a leg, and a bet with a hedge. See `_with_unknown_pushes`.
PUSH = (
    "Its line is a whole number, so it can push, which returns the stake. The expected value "
    "leaves that out."
)
PARLAY_PUSH = (
    "A leg on a whole number can push, which takes it out of the parlay and shortens its "
    "price. The expected value leaves that out."
)
# A parlay with such a leg beside one whose chance is known, which the report gives.
OTHER_LEG_PUSH = (
    "A leg on a whole number whose chance of a push is not given above can push too, and the "
    "expected value leaves that out."
)
HEDGE_PUSH = (
    "The hedged bet's line is a whole number: if it pushes, the hedge pushes too, both stakes "
    "come back and the amount it locks in is not won."
)

# What a parlay boost for same-game parlays alone is told, with some to look up or none.
SAME_GAME_ONLY = (
    "It is for same-game parlays alone, whose price the book sets itself, so no parlay "
    "across games is recommended."
)
_SAME_GAME_LISTED = (
    "the tool lists same-game parlays from NFL, college football, NBA and college basketball "
    "games for you to look up, of two or three legs from a game's moneyline, spread and total, "
    "or in the NFL up to five with player props among them."
)
NO_SAME_GAME = f"It is for same-game parlays alone, and none fits it: {_SAME_GAME_LISTED}"
# The same two for one that takes SGP+ or SGPx as well.
SAME_GAME_OR_PLUS = (
    "It is for same-game parlays and {name} alone, whose price the book sets itself, so no "
    "parlay of single legs across games is recommended."
)
NO_SAME_GAME_WITH_PLUS = (
    "It is for same-game parlays and {name} alone, and no same-game parlay fits it: "
    f"{_SAME_GAME_LISTED}"
)
# What a promotion that takes an SGP+ or SGPx is told when none is listed. The search can miss
# one, so it does not say that none exists.
NO_SGP_PLUS = (
    "The tool found no {name} that fits it. One needs a same-game parlay from one game, a leg "
    f"from another, and a boost on three to {MOST_LEGS} legs."
)
# Which same-game parlays of a game outside the NFL are not listed, as `same_game._measured`
# and the bands of `SIDE_TOTAL_LINKS` have it: said beside the line that none fits, since
# the notes that say it beside listed parlays are not shown then.
LEFT_OUT = {
    NCAAB: (
        "In college basketball a moneyline goes with the total only in a game whose spread "
        "was read. Where the favourite gives more than 5 points and up to 15, a side goes "
        "with the total only as the favourite's with the under or the underdog's with the "
        "over, and where it gives more than 20 only as the favourite's with the over or the "
        "underdog's with the under, and in both the favourite winning by less than the "
        "points does not go with the total."
    ),
    NCAAF: (
        "In college football a moneyline goes with the total only in a game whose spread was "
        "read. Where the favourite gives more than 14 points, a side goes with the total only "
        "as the favourite's with the over or the underdog's with the under, the favourite "
        "winning by less than the points does not go with it, and past 21 a moneyline goes "
        "with it only as the favourite's, beside its own spread."
    ),
    NBA: (
        "In the NBA a side goes with the total only as the favourite's with the over or the "
        "underdog's with the under. The favourite's moneyline with the underdog's spread is "
        "never listed."
    ),
}
# Why none is listed for a sport other than those in `MEASURED_SPORTS`.
UNMEASURED = (
    "the links between a same-game parlay's legs were measured only for the NFL, college "
    "football, the NBA and college basketball"
)
# Why no player prop is paired in a sport in `MEASURED_SPORTS` but not in `PROP_SPORTS`.
PROPS_UNMEASURED = "how a player prop goes with its game was measured only for the NFL"

# How the reports name a sport, by The Odds API's key for it, as in "for the NBA". A sport
# missing here is named by its key.
SPORT_NAMES: dict[str, str] = {
    NFL: "the NFL",
    NCAAF: "college football",
    NBA: "the NBA",
    NCAAB: "college basketball",
    "icehockey_nhl": "the NHL",
    "baseball_mlb": "MLB",
}

# Why an Early Win is valued for no sport but those in `early_win.MEASURED_SPORTS`.
EARLY_WIN_UNMEASURED = (
    "how often a team that goes up by a margin still loses was measured only for the NBA"
)
# What an Early Win says when moneylines it would take were left out for their chances.
EARLY_WIN_OUT_OF_RANGE = (
    f"Left out: moneylines whose fair chance is under {early_win.LOWEST_CHANCE:.0%} or over "
    f"{early_win.HIGHEST_CHANCE:.0%}, past the chances Early Win was measured at."
)

# Why a King of the Court has no hedge.
KING_NO_HEDGE = (
    "No hedge is worked out: the reward turns on who leads the night and not on this bet, so "
    "betting the other side would lock nothing in."
)
# What it says when no book read has a line to work the chances of leading out from.
KING_NO_LINES = (
    "No book read prices both sides of a points, rebounds and assists line for that night yet, "
    "so no player's chance of leading it can be worked out. Books add them on the day. Once the "
    "last game has started, it is too late to bet."
)
# What it says beside its play, since every player is taken to be worth about the same.
KING_ANY_PLAYER = (
    "Whoever you pick is worth about the same on average, since a likelier leader has more people "
    "sharing the pool, so this is the cheapest qualifying bet and not a call on who will lead. "
    "Any player below will do: a likely one pays little and more often, a long shot pays a lot "
    "and seldom."
)
# What it says when no likely leader has a bet to name: because the promotion's book has no line
# on any of them yet, or because none of its bets on them will do.
KING_BOOK_UNPRICED = (
    "{book} has no points, rebounds and assists line yet on any player likely enough to lead, so "
    "there is no bet to name. Read again nearer tip-off."
)
KING_NO_BET = (
    "{book} has no points, rebounds and assists bet on a player likely enough to lead that is "
    "inside this promotion's limits and can be valued."
)
# What it says of the night's games whose players are not in the running: those under way, and
# those no book has a line in yet.
KING_STARTED = (
    "{games} of that night's games {have} already started, so {its} players are not counted."
)
KING_ALL_STARTED = "That night's games have all started, so there is no bet left to make."
KING_UNPRICED = (
    "No book read prices both sides of a points, rebounds and assists line yet for {games}. Read "
    "again nearer tip-off."
)
KING_TOO_HIGH = (
    "With players missing, every chance of leading here is too high and every share too low."
)
# What it says of the games the odds provider no longer has, which `GAME_GONE` names. One put off
# to another night leaves the chances right, and one still on that night does not.
KING_GONE = "{its} players are not counted"
KING_ALL_GONE = "no player's chance of leading that night can be worked out"
KING_STILL_ON = (
    "If a game the odds provider no longer has is still to be played that night, every chance of "
    "leading here is too high and every share too low."
)
# And of the others, as a book may have priced only some of their players. A game already over is
# in no list that is free to read: The Odds API's scores have it, at 2 credits a read.
KING_COUNTED = (
    "Players counted, by game: {games}. A game already over is not in the list of games read, so "
    "the tool cannot tell if one is missing. If one is, or if a game here has only a few players "
    "or lacks its star, every chance of leading here is too high and every share too low."
)

# What each of two plays is told when they are on both sides of a game at a book that no
# hedge involves: the two together are one.
BOTH_SIDES = (
    "The play for {other} is on the other side of {game}, and at {book} too. {book}'s terms "
    "count betting on both sides of an event with bonus funds as abuse, so do not place both."
)

# Why a futures bet has no hedge, as a parlay has none.
FUTURES_NO_HEDGE = (
    "No hedge is worked out for a futures bet: its market has many outcomes, so no one bet "
    "at another book covers every way it can lose."
)

# Why a play on a moneyline has no hedge where a draw is priced, at its own book or at the other,
# and where the other book shows one side alone and the rest differ on the draw.
DRAW_NO_HEDGE = (
    "No hedge: a draw is priced on the moneyline, and a bet on the other side would not cover it."
)
DRAW_MAY_BE = (
    "No hedge: some books price a draw on this moneyline, and {book} does not show whether its "
    "line does, so a bet on the other side there may not cover it."
)
# And where the other book has its other side twice.
TWO_PRICES_NO_HEDGE = (
    "No hedge: {book} shows the other side of the best single bet at two prices, and nothing says "
    "which is right."
)

# How the reports name each way of taking a book's margin out of its prices.
METHOD_NAMES: dict[MarginMethod, str] = {
    "power": "more of it from the longer prices",
    "multiplicative": "the same share from every price",
}

# Every parlay is tried when there are no more than this many, which takes about a second.
MAX_PARLAYS_TRIED = 150_000

# Past that, a search starts from this many games at most: the ones whose best leg gives
# the least away. Twelve games make 924 parlays of six legs.
PARLAY_POOL = 12


@dataclass(frozen=True)
class Option:
    """One way to use a promotion."""

    # One bet, or the legs of a parlay.
    legs: tuple[Leg, ...]
    # The cash to stake, or the face value of a bonus bet.
    stake: float
    # The expected profit in dollars, with the hedge counted in when there is one.
    expected_value: float
    # The bet on the other side at another of the owner's books, and the profit either way.
    hedge_leg: Leg | None = None
    hedge: Hedge | None = None


@dataclass(frozen=True)
class Contender:
    """A player who could lead a King of the Court's night."""

    player: str
    # His chance of having the night's most points, rebounds and assists.
    chance: float
    # What each person who backed him is likely to be paid if he leads, in bonus bets.
    share: float
    # The cheapest bet on him that qualifies, in the market read. None when the book has none
    # inside the promotion's limits.
    leg: Leg | None = None
    # What that bet is worth on average, without the reward.
    bet_value: float = 0.0
    # Whether the promotion's book has a line on him at all, inside the limits or not.
    listed: bool = True


@dataclass(frozen=True)
class Recommendation:
    """The best use of a promotion at current prices, with and without a hedge.

    `unhedged` is None when no current market fits the promotion's limits. `hedged` is
    None as well when the book its hedges go to prices no opposite side, when it has no such
    book, when a draw is priced, and for parlays.
    """

    promotion: AnyPromotion
    unhedged: Option | None = None
    hedged: Option | None = None
    # What else to say about it: why a boosted price could not be valued, what the books
    # pay for the same bet without the boost, and which markets the Pennsylvania markets
    # list left out.
    remarks: tuple[str, ...] = ()
    # Why there is no hedge, when the Pennsylvania markets list, a draw or a side at two prices
    # is the reason.
    no_hedge: str | None = None
    # For a parlay boost that grows with the legs: each number of legs tried, with the
    # expected value of its best parlay, or None when no parlay of that many fits.
    by_legs: tuple[tuple[int, float | None], ...] = ()
    # For a parlay boost: same-game parlays to look up at the book, whose price the tool
    # cannot see. See `sportstools.promos.same_game`.
    same_game: tuple[SameGameParlay, ...] = ()
    # For a King of the Court: the players likely enough to lead the night, likeliest first.
    contenders: tuple[Contender, ...] = ()

    @property
    def worth_using(self) -> bool:
        return self.unhedged is not None and self.unhedged.expected_value > 0.0


def recommend(  # noqa: PLR0913 - what follows the method is optional, by name
    promotions: Iterable[AnyPromotion],
    events: Mapping[str, Sequence[Event]],
    now: datetime,
    method: MarginMethod = "power",
    *,
    listed: Mapping[str, Sequence[Event]] | None = None,
    gone: Mapping[str, Collection[AnyPromotion]] | None = None,
    offered: PaMarkets | None = None,
    players: Players | None = None,
    pushes: PushLookup | None = None,
) -> list[Recommendation]:
    """A recommendation for each promotion still active at `now`, in the order given.

    `events` holds the games of each sport, with prices, keyed by the sport's name.
    Games that have kicked off are left out, because their prices are in-play prices.
    A player two books spell differently is one player, by the name the promotion's own book
    gives. `listed` has every game the odds provider lists in each sport, with prices or without,
    and is `events` when it is not given: a promotion says which team it names is in none of them.
    `gone` has the ids of the games the odds provider no longer had when they were read on
    their own, each with the promotions it was read for. Those say what it leaves out. Any other
    says only to make sure of the game, and only when its bet is on it.
    With `offered`, the Pennsylvania markets list, a bet or a hedge is only ever in a
    market it has at that book for the sport, and the markets it leaves out are named.
    `players`, each player's team and position, lets a parlay boost pair a player prop
    with its game in a same-game parlay.

    With `pushes`, a whole-number line has the chance of a push counted before the bets are
    ranked. Without it, or where the chance is not known, a play on one says that it can push
    and that its value leaves that out.
    """
    gone = gone or {}
    listed = events if listed is None else listed
    active = [promotion for promotion in promotions if promotion.active(now)]
    # Worked out once for a book, however many of the promotions are its own.
    spelled = {
        book: {
            sport: [one_spelling(event, book) for event in listed]
            for sport, listed in events.items()
        }
        for book in {promotion.book for promotion in active}
    }
    recommendations = []
    for promotion in active:
        its_events = spelled[promotion.book]
        missing = {event_id for event_id, read_for in gone.items() if promotion in read_for}
        games = [
            event
            for sport in promotion.sports
            for event in its_events.get(sport, ())
            if not event.started(now) and promotion.names(event)
        ]
        not_listed, none_left = _not_listed(promotion, listed, now)
        if isinstance(promotion, BoostedPrice | KingOfTheCourt):
            # These two look at the night's games themselves, those under way among them.
            found = (
                _boosted_game(promotion, its_events, gone, missing, now, method, offered, pushes)
                if isinstance(promotion, BoostedPrice)
                else _king(promotion, games, its_events, missing, now, method, offered)
            )
            # With no game left, a boosted price says already to check its team, sport and days,
            # and a King of the Court, which names no team, that its night has no line.
            found = _with_unknown_pushes(found)
            recommendations.append(found if none_left else _saying(found, not_listed))
            continue
        sports = promotion.valued_sports
        left_out = offered.unlisted(promotion.book, sports, promotion.markets) if offered else []
        if len(left_out) == len(sports) * len(promotion.markets):
            recommendations.append(_nothing_to_read(promotion, left_out))
            continue
        if none_left:
            recommendations.append(Recommendation(promotion, remarks=tuple(not_listed)))
            continue
        props = promotion.prop_markets
        chances = fair_chances(games, method)
        if props:
            # A prop is valued across its market and the alternate lines beside it.
            chances |= family_chances(games, props, method)
        # A boost for same-game parlays alone counts no push, so it asks for no chance of one.
        same_game_only = isinstance(promotion, ParlayBoost) and promotion.parlay_type == "same_game"
        legs = _legs(
            promotion, games, chances, offered, props, pushes=None if same_game_only else pushes
        )
        if isinstance(promotion, ParlayBoost | ParlayInsurance):
            found = _parlay_recommendation(promotion, legs, players)
        elif isinstance(promotion, EarlyWin):
            found = _early_win(promotion, legs, offered)
        else:
            found = _single_recommendation(
                promotion, games, legs, method, offered=offered, players=players
            )
        found = _with_no_sgp_plus(_with_unmeasured(_with_only_same_game(found)))
        said = [
            *_props_said(promotion, games, props, left_out, players, missing=missing),
            *_bets_on_gone(found, gone, missing),
        ]
        if left_out:
            said += [_partly_listed(promotion, left_out), *_spreads_read(promotion, left_out)]
        recommendations.append(_with_unknown_pushes(_saying(found, [*said, *not_listed])))
    return _with_both_sides(recommendations)


def _saying(found: Recommendation, said: Sequence[str]) -> Recommendation:
    """The recommendation with more said of it. One with no play still says why first."""
    if not said:
        return found
    kept = found.remarks or (() if found.unhedged else (NO_FIT,))
    return replace(found, remarks=(*kept, *said))


def _not_listed(
    promotion: AnyPromotion, listed: Mapping[str, Sequence[Event]], now: datetime
) -> tuple[list[str], bool]:
    """What to say of the teams a promotion names that no listed game has, and whether that, or
    its days, leaves it no game at all. Nothing is said unless each of its sports was listed: a
    team can be in the one that was not."""
    if any(sport not in listed for sport in promotion.sports):
        return [], False
    games = [event for sport in promotion.sports for event in listed[sport]]
    if promotion.futures:
        names = {
            outcome.name
            for event in games
            for book in event.books
            for market in book.markets
            for outcome in market.outcomes
        }
    else:
        names = {f"{event.away_team or ''} {event.home_team or ''}" for event in games}
    if not names:
        return [], False
    unknown = [
        typed for typed in promotion.games if not any(name_holds(name, typed) for name in names)
    ]
    if promotion.futures:
        return ([NO_OUTCOME.format(names=" or ".join(unknown))] if unknown else []), False
    windowed = promotion.kickoff_from is not None or promotion.kickoff_to is not None
    coming = any(not event.started(now) and promotion.names(event) for event in games)
    said = teams_said(
        promotion.games,
        unknown,
        "the sport",
        " in the days it is for" if windowed else "",
        coming=coming,
    )
    return said, bool(said) and not coming


def teams_said(
    names: Sequence[str], unknown: Sequence[str], check: str, days: str = "", *, coming: bool
) -> list[str]:
    """What to say of the teams named, each by a part of its name. No listed game has those that
    are `unknown`, and `check` is what to look at beside the name. Unless a game is `coming`, none
    of the others' games is still to kick off, or, with no team named, none in the `days`."""
    said = []
    if unknown:
        name = "name" if len(unknown) == 1 else "names"
        said.append(
            f"No listed game has a team called {' or '.join(unknown)}. Check the {name} and "
            f"{check}."
        )
    others = [name for name in names if name not in unknown]
    if not coming and (others or (days and not names)):
        team = f" with a team called {' or '.join(others)}" if others else ""
        said.append(f"No listed game{team} is still to kick off{days}.")
    return said


def _with_both_sides(found: Sequence[Recommendation]) -> list[Recommendation]:
    """The recommendations, with a word on each two plays that are on both sides of a game at
    a book that no hedge involves.

    Each promotion is valued by itself, so nothing else keeps the plays of two of them apart.
    A play at another book is not looked at, and nor is a smart bet or a bet in the log.
    """
    said: list[tuple[str, ...]] = [()] * len(found)
    for (one, first), (two, second) in combinations(enumerate(found), 2):
        book = first.promotion.book
        if first.promotion.hedge_book is not None or second.promotion.book != book:
            continue
        game = _both_sides(first, second)
        if game is not None:
            for index, other in ((one, second), (two, first)):
                line = BOTH_SIDES.format(
                    other=other.promotion.name, game=_matchup(game), book=BOOK_NAMES[book]
                )
                said[index] = (*said[index], line)
    return [
        replace(each, remarks=(*each.remarks, *lines)) if lines else each
        for each, lines in zip(found, said, strict=True)
    ]


def _both_sides(first: Recommendation, second: Recommendation) -> Event | None:
    """The game that the plays of two promotions are on both sides of, if there is one."""
    if first.unhedged is None or second.unhedged is None:
        return None
    for leg, other in product(first.unhedged.legs, second.unhedged.legs):
        if leg.event.event_id == other.event.event_id and _against(leg, other):
            return leg.event
    return None


def _against(leg: Leg, other: Leg) -> bool:
    """Whether two bets on one game are on its two sides: on one team and the other, by the
    moneyline or the spread, or on the over and the under of one total or one player's prop."""
    # A futures market has a field of outcomes, not two sides.
    if OUTRIGHTS in (leg.market, other.market) or leg.outcome.name == other.outcome.name:
        return False
    ours, theirs = family(leg.market), family(other.market)
    teams = {MONEYLINE, SPREADS}
    return {ours, theirs} <= teams or (
        ours == theirs and leg.outcome.description == other.outcome.description
    )


def _matchup(event: Event) -> str:
    return f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"


def game_gone(games: Sequence[Event], so: str) -> str:
    """What is said of games the odds provider no longer has: which, what that means, `so`, and
    how to look again. An "{its}" in `so` is written for one game or for more."""
    its = "its" if len(games) == 1 else "their"
    names = _and([_matchup(game) for game in games])
    return GAME_GONE.format(games=names, so=so.format(its=its))


def still_to_be_played(games: Sequence[Event]) -> str:
    """To make sure of games the odds provider no longer has, once they have been named."""
    are = "is" if len(games) == 1 else "are"
    return GONE_BET.format(games=_and([_matchup(game) for game in games]), are=are)


def _bets_on_gone(
    found: Recommendation, gone: Collection[str], named: Collection[str]
) -> list[str]:
    """What to say of the games of a promotion's bets that the odds provider no longer has: the
    read of the whole sport can have brought prices on them. Those `named` are in the report
    already, as they were read for this promotion."""
    options = [option for option in (found.unhedged, found.hedged) if option is not None]
    legs = [
        *(leg for option in options for leg in (*option.legs, option.hedge_leg) if leg is not None),
        *(leg for parlay in found.same_game for leg in parlay.legs),
    ]
    games = {leg.event.event_id: leg.event for leg in legs if leg.event.event_id in gone}
    known = [game for event_id, game in games.items() if event_id in named]
    others = [game for event_id, game in games.items() if event_id not in named]
    return [
        *([still_to_be_played(known)] if known else []),
        *([game_gone(others, GONE_CHECK)] if others else []),
    ]


def _with_unknown_pushes(found: Recommendation) -> Recommendation:
    """The recommendation, with a word on each play whose line can push when the chance of it
    is not known, and so not counted.

    A spread or a total on a whole number pushes when the result lands on it, and the
    stake comes back. The fair chances are a book's two sides with the push left out, so
    the expected value is then mostly a little high, and a hedge's amount is not won on a push.
    Alternate lines are where whole numbers are most often offered. Where the chance is
    known it is counted, and the report gives it beside the bet.
    """
    said = []
    option = found.unhedged
    if option is not None and any(_push_unknown(leg) for leg in option.legs):
        if len(option.legs) == 1:
            said.append(PUSH)
        else:
            known = any(leg.push is not None for leg in option.legs)
            said.append(OTHER_LEG_PUSH if known else PARLAY_PUSH)
    hedged = found.hedged
    if (
        hedged is not None
        and hedged.hedge is not None
        and any(_push_unknown(leg) for leg in hedged.legs)
    ):
        said.append(HEDGE_PUSH)
    return replace(found, remarks=(*found.remarks, *said)) if said else found


def _push_unknown(leg: Leg) -> bool:
    """Whether a leg can push and the chance of it is not known."""
    return leg.can_push and leg.push is None


def _with_only_same_game(found: Recommendation) -> Recommendation:
    """The recommendation, saying that same-game parlays to look up are all that fits it,
    when they are and nothing else says why it has no play."""
    if found.unhedged is not None or not found.same_game or found.remarks:
        return found
    name = sgp_plus.NAMES[found.promotion.book]
    several = [bool(parlay.others) for parlay in found.same_game]
    if all(several):
        said = ONLY_SGP_PLUS.format(name=name)
    else:
        said = ONLY_WITH_SGP_PLUS.format(name=name) if any(several) else ONLY_SAME_GAME
    return replace(found, remarks=(said,))


def _none_of_one_game(promotion: ParlayBoost) -> str:
    """What a boost for same-game parlays alone, or with SGP+ or SGPx, says when no same-game
    parlay fits it."""
    if promotion.sgp_plus:
        return NO_SAME_GAME_WITH_PLUS.format(name=sgp_plus.NAMES[promotion.book])
    return NO_SAME_GAME


def _with_unmeasured(found: Recommendation) -> Recommendation:
    """The recommendation, saying which of its sports it lists no same-game parlays for.

    Same-game parlays are listed only where the links between their legs were measured,
    so a parlay boost, or a profit boost that takes parlays, says so of any other sport it
    covers, unless it takes parlays across games alone. A boost for same-game parlays
    alone that covers none of the sports measured says it in place of "none fits".
    """
    promotion = found.promotion
    if isinstance(promotion, EarlyWin):
        return _early_win_unmeasured(found, promotion)
    if not isinstance(promotion, ParlayBoost) and not (
        isinstance(promotion, ProfitBoost) and promotion.parlays
    ):
        return found
    unmeasured = [
        SPORT_NAMES.get(sport, sport) for sport in promotion.sports if sport not in MEASURED_SPORTS
    ]
    if promotion.parlay_type == "across_games" or not unmeasured:
        return found
    sports = _and(unmeasured)
    if (
        isinstance(promotion, ParlayBoost)
        and promotion.parlay_type == "same_game"
        and len(unmeasured) == len(promotion.sports)
    ):
        # This takes the place of the line that says none fits, and any other is kept.
        kinds, none = "same-game parlays", "none"
        if promotion.sgp_plus:
            kinds, none = f"{kinds} and {sgp_plus.NAMES[promotion.book]}", "neither"
        said = f"It is for {kinds} alone, and the tool lists {none} for {sports}: {UNMEASURED}."
        replaced = _none_of_one_game(promotion)
        others = tuple(remark for remark in found.remarks if remark != replaced)
        return replace(found, remarks=(said, *others))
    # A promotion with no play says why in place of the usual line, so it is kept.
    kept = found.remarks or (() if found.unhedged else (NO_FIT,))
    said = f"The tool lists no same-game parlays for {sports}: {UNMEASURED}."
    return replace(found, remarks=(*kept, said))


def _with_no_sgp_plus(found: Recommendation) -> Recommendation:
    """The recommendation, saying so where its promotion takes an SGP+ or SGPx and none is
    listed. A sport with no same-game parlays says why by itself: see `_with_unmeasured`."""
    promotion = found.promotion
    if (
        not isinstance(promotion, ParlayBoost | ProfitBoost)
        or not promotion.sgp_plus
        or any(parlay.others for parlay in found.same_game)
        or not MEASURED_SPORTS & set(promotion.sports)
    ):
        return found
    # A promotion with no play says why in place of the usual line, so it is kept.
    kept = found.remarks or (() if found.unhedged else (NO_FIT,))
    said = NO_SGP_PLUS.format(name=sgp_plus.NAMES[promotion.book])
    return replace(found, remarks=(*kept, said))


def _early_win_unmeasured(found: Recommendation, promotion: EarlyWin) -> Recommendation:
    """An Early Win, saying which of its sports the tool does not value it for.

    For a promotion with no sport measured, the line takes the place of the one that says
    none fits. For one with some, it follows the play.
    """
    unmeasured = [
        SPORT_NAMES.get(sport, sport)
        for sport in promotion.sports
        if sport not in early_win.MEASURED_SPORTS
    ]
    if not unmeasured:
        return found
    said = f"The tool values no Early Win for {_and(unmeasured)}: {EARLY_WIN_UNMEASURED}."
    if len(unmeasured) == len(promotion.sports):
        return replace(found, remarks=(said, *found.remarks))
    # A promotion with no play says why in place of the usual line, so it is kept.
    kept = found.remarks or (() if found.unhedged else (NO_FIT,))
    return replace(found, remarks=(*kept, said))


def _and(names: Sequence[str]) -> str:
    """The names joined as a sentence would join them: "a", "a and b", "a, b and c"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _single_recommendation(  # noqa: PLR0913 - what a single bet's search needs
    promotion: BonusBet | ProfitBoost | NoSweat | DepositMatch | BetAndGet,
    games: Sequence[Event],
    legs: Sequence[Leg],
    method: MarginMethod,
    *,
    offered: PaMarkets | None,
    players: Players | None,
) -> Recommendation:
    """The best single bet for a promotion, and its best parlay when it takes one."""
    found = _best_single(promotion, legs, offered)
    if isinstance(promotion, ProfitBoost) and promotion.parlays:
        found = _with_parlays(found, promotion, legs, players)
    if promotion.futures:
        found = _futures(found, games, method)
    return found


def _nothing_to_read(
    promotion: AnyPromotion, left_out: Sequence[tuple[str, str]]
) -> Recommendation:
    """A promotion none of whose markets is read: the list has none of them at its book, or
    it is an Early Win for no sport it was measured for, which says so in place of that."""
    if not isinstance(promotion, EarlyWin):
        return Recommendation(promotion, remarks=(_none_listed(promotion, left_out),))
    said = (_none_listed(promotion, left_out),) if promotion.valued_sports else ()
    return _with_unmeasured(Recommendation(promotion, remarks=said))


def _markets_named(promotion: AnyPromotion, left_out: Sequence[tuple[str, str]]) -> str:
    """The markets left out, with their sport when the promotion covers more than one."""
    if len(promotion.valued_sports) == 1:
        return ", ".join(market for _, market in left_out)
    return ", ".join(f"{market} for {sport}" for sport, market in left_out)


def _none_listed(promotion: AnyPromotion, left_out: Sequence[tuple[str, str]]) -> str:
    """What a promotion is told when the list has none of its markets at its book."""
    book = BOOK_NAMES.get(promotion.book, promotion.book)
    sports = ", ".join(promotion.valued_sports)
    return (
        f"None of its markets is on {LIST_NAME} at {book} for {sports}: "
        f"{_markets_named(promotion, left_out)}. Add one to pa-markets.toml once you have "
        "seen it offered there in Pennsylvania."
    )


def _partly_listed(promotion: AnyPromotion, left_out: Sequence[tuple[str, str]]) -> str:
    """What a promotion is told when the list leaves some of its markets out."""
    book = BOOK_NAMES.get(promotion.book, promotion.book)
    return (
        f"Left out, because {LIST_NAME} does not have them at {book}: "
        f"{_markets_named(promotion, left_out)}."
    )


def _spreads_read(promotion: AnyPromotion, left_out: Sequence[tuple[str, str]]) -> tuple[str, ...]:
    """What a promotion is told when its games' spreads were read though the list leaves
    them out at its book: its same-game parlays pair a moneyline with the total only in a
    game whose spread is known (`needs_spread`), as the prices were read for it."""
    if isinstance(promotion, ParlayBoost):
        parlay = promotion
    elif isinstance(promotion, ProfitBoost) and promotion.parlays:
        parlay = promotion.as_parlay()
    else:
        return ()
    sports = [
        SPORT_NAMES.get(sport, sport)
        for sport in promotion.valued_sports
        if (sport, SPREADS) in left_out
        and needs_spread(
            parlay,
            sport,
            {market for market in promotion.main_markets if (sport, market) not in left_out},
        )
    ]
    if not sports:
        return ()
    return (
        f"Its {_and(sports)} spreads were read all the same, for a credit, though none is "
        "recommended: a moneyline goes with the total in a same-game parlay only where the "
        "game's spread is known, which tells its band.",
    )


def position(
    promotion: BonusBet | ProfitBoost | NoSweat | DepositMatch | BetAndGet, price: float
) -> Position:
    """The promotion played with one bet at `price`."""
    match promotion:
        case BonusBet():
            # A push gives it back as a bonus bet, which counts as one does elsewhere.
            return valuation.bonus_bet(promotion.amount, price, DEFAULT_BONUS_BET_VALUE / 100.0)
        case ProfitBoost():
            boost = promotion.boost / 100.0
            stake = valuation.largest_boosted_stake(
                price, boost, promotion.max_stake, promotion.max_extra
            )
            return valuation.profit_boost(stake, price, boost, promotion.max_extra)
        case NoSweat():
            return valuation.no_sweat(promotion.max_stake, price, promotion.refund_value)
        case DepositMatch():
            return valuation.deposit_match(promotion.amount, promotion.required_wagering, price)
    # A bet-and-get is the only kind left.
    return valuation.bet_and_get(
        promotion.stake, price, promotion.bonus_value, requires_win=promotion.requires_win
    )


def _props_read(games: Sequence[Event], props: Collection[str]) -> str:
    """How many games the markets the promotion reads one game at a time were found in, and
    which markets: its player props, its alternate lines or both.

    Only a market the Pennsylvania markets list has at its book is read, but a remark
    elsewhere names the ones it left out, so all are counted here.
    """
    priced = sum(
        1
        for event in games
        if any(market.key in props for book in event.books for market in book.markets)
    )
    markets = ", ".join(props)
    kind = _one_game_kind(props)
    if not priced:
        return f"No book read prices its {kind} ({markets}) in the games it covers."
    covered = len(games)
    return (
        f"Its {kind} ({markets}) were priced in {priced} of {covered} "
        f"game{'' if covered == 1 else 's'} it covers."
    )


def _one_game_kind(props: Collection[str]) -> str:
    """What the markets read one game at a time are, in the report's words."""
    alternates = sum(alternate_line(market) for market in props)
    if not alternates:
        return "player props"
    if alternates == len(props):
        return "alternate lines"
    return "player props and alternate lines"


def _props_said(  # noqa: PLR0913 - what `recommend` found, passed on whole
    promotion: AnyPromotion,
    games: Sequence[Event],
    props: Collection[str],
    left_out: Sequence[tuple[str, str]],
    players: Players | None,
    *,
    missing: Collection[str],
) -> list[str]:
    """What to say of the player props a promotion names, once any of them was read. `missing`
    has the ids of the games read for it that the odds provider no longer has."""
    props_left_out = [market for _, market in left_out if market in props]
    if not props or len(props_left_out) >= len(promotion.sports) * len(props):
        return []
    said = [_props_read(games, props)]
    if gone := [event for event in games if event.event_id in missing]:
        said.append(game_gone(gone, f"{{its}} {_one_game_kind(props)} are not counted"))
    if isinstance(promotion, ParlayBoost):
        parlay = promotion
    elif isinstance(promotion, ProfitBoost) and promotion.parlays:
        parlay = promotion.as_parlay()
    else:
        return said
    # What goes in a same-game parlay is said only where same-game parlays are listed. A
    # boost for parlays across games alone takes none, and for a sport that was not
    # measured `_with_unmeasured` says why none is listed.
    pairs = parlay.parlay_type != "across_games" and lists_same_game(parlay)
    player_props = [market for market in props if not alternate_line(market)]
    if player_props and pairs:
        # Sleeper's player list is read only for a prop read in a sport that pairs props.
        asked = any(
            sport in PROP_SPORTS and (sport, market) not in left_out
            for sport in parlay.sports
            for market in player_props
        )
        if covers_prop_sport(parlay) and (
            unpaired := _unpaired(player_props, players, asked=asked)
        ):
            said.append(unpaired)
        if unpropped := [
            SPORT_NAMES.get(sport, sport)
            for sport in parlay.sports
            if sport in MEASURED_SPORTS and sport not in PROP_SPORTS
        ]:
            said.append(
                "The tool pairs no player props in same-game parlays for "
                f"{_and(unpropped)}: {PROPS_UNMEASURED}."
            )
    alternates = [market for market in props if alternate_line(market)]
    if alternates and pairs:
        said.append(
            "Its alternate lines are left out of same-game parlays, which are built from each "
            f"game's moneyline, main spread and main total: {', '.join(alternates)}."
        )
    return said


def _unpaired(props: Collection[str], players: Players | None, *, asked: bool) -> str | None:
    """Which of a parlay boost's player props are not paired in same-game parlays, and why.
    `asked` says whether each player's team was asked for, as it is only for a prop read in
    a sport that pairs props."""
    if players is None and asked:
        return (
            "Its player props are not paired in same-game parlays: that needs each player's "
            "team, from Sleeper's player list, which could not be read."
        )
    unmeasured = sorted({market for market in props if family(market) not in PROP_LINKS})
    if not unmeasured:
        return None
    return (
        "Not paired in same-game parlays, because how they go with their game was not "
        f"measured: {', '.join(unmeasured)}."
    )


def _legs(  # noqa: PLR0913 - the push chances are a keyword with a default
    promotion: AnyPromotion,
    games: Sequence[Event],
    chances: Mapping[Selection, FairChance],
    offered: PaMarkets | None = None,
    props: Collection[str] = (),
    *,
    pushes: PushLookup | None = None,
) -> list[Leg]:
    """Every outcome the promotion's book offers, at one price in its market, that has a fair
    chance, in a fixed order, each with the chance of a push where `pushes` knows it.

    A player prop's fair chance is looked up by its market family, as `family_chances`
    keys it, so a line in the alternate market finds the consensus of the main one.
    """
    counted = None if pushes is None else GamePushes(pushes, chances)
    legs = []
    for event in games:
        book = event.book(promotion.book)
        markets = [
            market
            for market in (book.markets if book else ())
            if market.key in promotion.markets
            and (offered is None or offered.offers(promotion.book, event.sport, market.key))
        ]
        for market in markets:
            for outcome in market.outcomes:
                if promotion.futures and not promotion.picks(outcome.name):
                    continue
                key = selection(event, market, outcome)
                if market.key in props:
                    key = replace(key, market=family(market.key))
                chance = chances.get(key)
                if (
                    chance is not None
                    and loggable(outcome.price)
                    and not at_two_prices(market, outcome)
                ):
                    push = None if counted is None else counted.chance(event, market.key, outcome)
                    legs.append(
                        Leg(
                            event,
                            promotion.book,
                            market.key,
                            outcome,
                            market.updated,
                            chance,
                            push,
                        )
                    )
    return sorted(legs, key=_order)


def loggable(price: float) -> bool:
    """Whether a bet at this price, as decimal odds, is one the bet log takes
    (`LONGEST_PRICE`)."""
    return SHORTEST_PRICE <= price <= LONGEST_PRICE


def _order(leg: Leg) -> tuple[datetime, str, str, str, float]:
    outcome = leg.outcome
    return (leg.event.kickoff, leg.event.event_id, leg.market, outcome.name, outcome.point or 0.0)


def _best_single(
    promotion: BonusBet | ProfitBoost | NoSweat | DepositMatch | BetAndGet,
    legs: Sequence[Leg],
    offered: PaMarkets | None = None,
) -> Recommendation:
    """The best single bet for a promotion, and the best with a hedge.

    The hedged bets are ranked by the amount locked in. A line that can push locks nothing in
    when it does, since the hedge pushes with it, so there the amount counts for the rest of
    the time and what a push is worth for its own.
    """
    unhedged: Option | None = None
    hedged: Option | None = None
    most_locked_in = -math.inf
    for leg in legs:
        if not promotion.accepts(leg.price):
            continue
        played = position(promotion, leg.price)
        value = played.expected_value(leg.probability, leg.push_chance)
        if unhedged is None or value > unhedged.expected_value:
            unhedged = Option((leg,), played.stake, value)
        if promotion.futures:
            continue
        hedge_leg = _hedge_leg(promotion, leg, offered)
        if hedge_leg is None:
            continue
        hedge = played.hedge(hedge_leg.price)
        locked_in = played.with_push(hedge.guaranteed, leg.push_chance)
        if locked_in > most_locked_in:
            most_locked_in = locked_in
            hedged = _with_hedge(played, leg, hedge_leg, hedge)
    no_hedge = None
    if promotion.futures:
        no_hedge = FUTURES_NO_HEDGE
    elif hedged is None:
        no_hedge = _why_no_hedge(promotion, unhedged, promotion.markets, offered)
    return Recommendation(promotion, unhedged, hedged, no_hedge=no_hedge)


def _with_hedge(played: Position, leg: Leg, hedge_leg: Leg, hedge: Hedge) -> Option:
    """A bet with its hedge, valued with the push counted: both bets push together."""
    either = (
        leg.probability * hedge.profit_if_bet_wins
        + (1.0 - leg.probability) * hedge.profit_if_hedge_wins
    )
    value = played.with_push(either, leg.push_chance)
    return Option((leg,), played.stake, value, hedge_leg, hedge)


def lead_and_lose(promotion: EarlyWin, leg: Leg) -> float:
    """The chance that a moneyline's team leads by the promotion's margin and loses, from
    the model fitted on the games measured."""
    return early_win.lead_and_lose(leg.probability, promotion.margin)


def _early_win(
    promotion: EarlyWin, legs: Sequence[Leg], offered: PaMarkets | None
) -> Recommendation:
    """The best moneyline for an Early Win, with and without a hedge.

    Only the sports it was measured for are valued, and only teams whose fair chance is
    in the range measured. A bet is paid as a win with the team's fair chance and its
    fitted chance of leading by the margin and losing, added; the report says beside each
    play on a long underdog that its figure may be high. The hedge is the other team's
    moneyline at the book its hedges go to, staked to even out the team winning and the team
    losing without the lead: when it leads and loses, both are paid. That chance of both
    is what the hedge keeps, so the hedged bets are ranked by expected value too, not by
    the amount locked in, which a hedge on any moneyline holds near nothing.
    """
    measured = [leg for leg in legs if leg.event.sport in early_win.MEASURED_SPORTS]
    taken = [leg for leg in measured if promotion.accepts(leg.price)]
    usable = [leg for leg in taken if early_win.in_range(leg.probability)]
    unhedged: Option | None = None
    hedged: Option | None = None
    for leg in usable:
        extra = lead_and_lose(promotion, leg)
        played = valuation.early_win(promotion.max_stake, leg.price)
        value = played.expected_value(valuation.paid_chance(leg.probability, extra))
        if unhedged is None or value > unhedged.expected_value:
            unhedged = Option((leg,), played.stake, value)
        hedge_leg = _hedge_leg(promotion, leg, offered)
        if hedge_leg is None:
            continue
        hedge = played.hedge(hedge_leg.price)
        both = valuation.early_win_hedged(hedge, hedge_leg.price, leg.probability, extra)
        if hedged is None or both > hedged.expected_value:
            hedged = Option((leg,), played.stake, both, hedge_leg, hedge)
    remarks: tuple[str, ...] = ()
    if len(usable) < len(taken):
        remarks = (EARLY_WIN_OUT_OF_RANGE,) if unhedged else (NO_FIT, EARLY_WIN_OUT_OF_RANGE)
    no_hedge = None
    if hedged is None:
        no_hedge = _why_no_hedge(promotion, unhedged, promotion.markets, offered)
    return Recommendation(promotion, unhedged, hedged, remarks, no_hedge)


def expected_figures(
    games: Iterable[Event], method: MarginMethod = "power"
) -> dict[tuple[str, str], float]:
    """The points, rebounds and assists the books expect of each player, by his game and name.

    Each book that prices both sides of a line on him gives a figure: its line, moved by how
    far its fair chance leans to one side. The books are averaged, and may show different
    lines. A book with several lines counts once, by the one priced nearest to even.
    """
    found: dict[tuple[str, str], list[float]] = {}
    for event in games:
        for book in event.books:
            market = book.market(night_leader.POINTS_REBOUNDS_ASSISTS)
            nearest: dict[str, tuple[float, float]] = {}
            for outcome in market.outcomes if market else ():
                sides = line(market, outcome) if market else None
                if (
                    outcome.name != "Over"
                    or outcome.description is None
                    or outcome.point is None
                    or sides is None
                ):
                    continue
                fair = fair_probabilities([side.price for side in sides], method)
                over = fair[sides.index(outcome)]
                lean = (abs(over - 0.5), night_leader.expected_from(outcome.point, over))
                nearest[outcome.description] = min(lean, nearest.get(outcome.description, lean))
            for player, (_, figure) in nearest.items():
                found.setdefault((event.event_id, player), []).append(figure)
    return {player: sum(figures) / len(figures) for player, figures in found.items()}


def _king(  # noqa: PLR0913, PLR0917 - what `recommend` was given, passed on whole
    promotion: KingOfTheCourt,
    games: Sequence[Event],
    events: Mapping[str, Sequence[Event]],
    gone: Collection[str],
    now: datetime,
    method: MarginMethod,
    offered: PaMarkets | None,
) -> Recommendation:
    """The cheapest bet that qualifies for a King of the Court, and who could lead the night.

    Every player with a line that night is in the running, whichever book prices him. Each
    likely enough to lead is a contender, with his cheapest bet at the promotion's book. The
    play is the contender worth most: what his share is worth, which is the same for each of
    them as long as the people entered back players as often as they lead, less what the bet
    gives away. `games` are the night's still to start, and `events` also has those under way.
    Players in those, in a game the odds provider no longer has, and players no book has a line
    on yet, cannot be counted, and the report says so.
    """
    sports, market = promotion.sports, promotion.markets
    left_out = offered.unlisted(promotion.book, sports, market) if offered else []
    if left_out:
        return _nothing_to_read(promotion, left_out)
    started = sum(
        event.started(now) and promotion.names(event)
        for sport in sports
        for event in events.get(sport, ())
    )
    missing = [event for event in games if event.event_id in gone]
    games = [event for event in games if event.event_id not in gone]
    expected = expected_figures(games, method)
    if not expected:
        return Recommendation(promotion, remarks=_king_without_lines(games, missing, started))
    chances = night_leader.lead_chances(list(expected.values()))
    legs = _king_legs(
        promotion,
        _legs(promotion, games, family_chances(games, market, method), offered, market),
    )
    listed = _king_listed(promotion, games)
    contenders = []
    best: Option | None = None
    for key, chance in sorted(zip(expected, chances, strict=True), key=lambda each: -each[1]):
        if chance < night_leader.LOWEST_CHANCE:
            break
        share = night_leader.share(promotion.pool, promotion.entrants, chance)
        found = legs.get(key)
        if found is None:
            contenders.append(Contender(key[1], chance, share, listed=key in listed))
            continue
        reward = chance * share * promotion.bonus_bet_value / 100.0
        value = valuation.bet_and_get(promotion.stake, found.price, reward).expected_value(
            found.probability, found.push_chance
        )
        alone = promotion.stake * (found.return_with_push - 1.0)
        contenders.append(Contender(key[1], chance, share, found, alone))
        if best is None or value > best.expected_value:
            best = Option((found,), promotion.stake, value)
    if best:
        play = KING_ANY_PLAYER
    else:
        said = KING_NO_BET if any(each.listed for each in contenders) else KING_BOOK_UNPRICED
        play = said.format(book=BOOK_NAMES.get(promotion.book, promotion.book))
    return Recommendation(
        promotion,
        best,
        remarks=(play, *_king_counted(games, missing, expected, started)),
        no_hedge=KING_NO_HEDGE,
        contenders=tuple(contenders),
    )


def _king_legs(promotion: KingOfTheCourt, legs: Iterable[Leg]) -> dict[tuple[str, str], Leg]:
    """The cheapest bet inside the promotion's limits on each player who has one."""
    cheapest: dict[tuple[str, str], Leg] = {}
    for leg in legs:
        key = (leg.event.event_id, leg.outcome.description or "")
        held = cheapest.get(key)
        if promotion.accepts(leg.price) and (held is None or leg.fair_return > held.fair_return):
            cheapest[key] = leg
    return cheapest


def _king_listed(promotion: KingOfTheCourt, games: Iterable[Event]) -> set[tuple[str, str]]:
    """The players the promotion's book has a line on, inside its limits or not."""
    books = ((event.event_id, event.book(promotion.book)) for event in games)
    markets = (
        (event_id, book.market(night_leader.POINTS_REBOUNDS_ASSISTS))
        for event_id, book in books
        if book is not None
    )
    return {
        (event_id, outcome.description)
        for event_id, market in markets
        if market is not None
        for outcome in market.outcomes
        if outcome.description is not None
    }


def _king_started(started: int) -> list[str]:
    """That some of the night's games are under way, when any are."""
    if not started:
        return []
    have, its = ("has", "its") if started == 1 else ("have", "their")
    return [KING_STARTED.format(games=started, have=have, its=its)]


def _king_without_lines(
    games: Sequence[Event], missing: Sequence[Event], started: int
) -> tuple[str, ...]:
    """Why no player's chance of leading can be worked out: no line yet in the `games` still to
    start, or none of those left, as all have started or are `missing` from the odds provider."""
    if games:
        gone = [game_gone(missing, KING_GONE)] if missing else []
        return (KING_NO_LINES, *_king_started(started), *gone)
    if missing:
        return (game_gone(missing, KING_ALL_GONE), *_king_started(started))
    return (KING_ALL_STARTED if started else KING_NO_LINES,)


def _king_counted(
    games: Iterable[Event],
    missing: Sequence[Event],
    expected: Iterable[tuple[str, str]],
    started: int,
) -> list[str]:
    """How much of the night the chances of leading were worked out from: the games whose
    players are not counted, under way, with no line yet or `missing` from the odds provider,
    and how many players are counted in each of the others."""
    counted = Counter(event_id for event_id, _ in expected)
    priced, unpriced = [], []
    for event in games:
        name = _matchup(event)
        if players := counted[event.event_id]:
            priced.append(f"{players} in {name}")
        else:
            unpriced.append(name)
    said = _king_started(started)
    if unpriced:
        said.append(KING_UNPRICED.format(games=", ".join(unpriced)))
    if said:
        said.append(KING_TOO_HIGH)
    if missing:
        said += [game_gone(missing, KING_GONE), KING_STILL_ON]
    return [*said, KING_COUNTED.format(games=", ".join(priced))]


def _futures(found: Recommendation, games: Sequence[Event], method: MarginMethod) -> Recommendation:
    """A futures play, with what it would be worth with the margin taken out the other way.

    A futures market's margin is large and spread unevenly over its field, so the way it
    is taken out moves the fair chance more than it does on a game. The play keeps
    `method`'s value; the other's is said beside it, so a close call can be seen as one.
    """
    option = found.unhedged
    promotion = found.promotion
    # Only these kinds take a futures market.
    if option is None or not isinstance(promotion, BonusBet | ProfitBoost | NoSweat):
        return found
    (leg,) = option.legs
    other: MarginMethod = "multiplicative" if method == "power" else "power"
    chance = fair_chances(games, other).get(
        Selection(leg.event.event_id, leg.market, leg.outcome.name)
    )
    if chance is None:
        return found
    value = position(promotion, leg.price).expected_value(chance.probability)
    said = (
        f"With the margin taken out as {METHOD_NAMES[other]}, in place of "
        f"{METHOD_NAMES[method]}, its fair chance would be {chance.probability:.1%} and its "
        f"expected value {_dollars(value)}."
    )
    return replace(found, remarks=(*found.remarks, said))


def _dollars(amount: float) -> str:
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def _why_no_hedge(
    promotion: AnyPromotion,
    play: Option | None,
    markets: tuple[str, ...],
    offered: PaMarkets | None,
) -> str | None:
    """Why a promotion with no hedge has none, when a draw, a side at two prices or the list is the
    reason, in the words of the report. What keeps its `play` from one comes first, as no market
    added to the list would give that bet a hedge. A draw in another game says nothing of it."""
    legs, other = play.legs if play else (), promotion.hedge_book
    draws = {draw for leg in legs for draw in _draws(promotion, leg)}
    if True in draws:
        return DRAW_NO_HEDGE
    if None in draws and other is not None:
        # A play has a fair chance, so its own book's line is known, and the other's is not.
        return DRAW_MAY_BE.format(book=BOOK_NAMES[other])
    if other is not None and any(_other_side_twice(leg, other, offered) for leg in legs):
        return TWO_PRICES_NO_HEDGE.format(book=BOOK_NAMES[other])
    return None if offered is None else _hedge_unlisted(promotion, markets, offered)


def _other_side_twice(leg: Leg, book: str, offered: PaMarkets | None) -> bool:
    """Whether a market of the book that could hedge a bet has its other side at two prices."""
    return any(
        side.name != leg.outcome.name and at_two_prices(market, side)
        for market in _family_markets(leg.event, book, leg.market)
        if offered is None or offered.offers(book, leg.event.sport, market.key)
        for side in on_line(market, leg.outcome)
    )


def _hedge_unlisted(
    promotion: AnyPromotion, markets: tuple[str, ...], offered: PaMarkets
) -> str | None:
    """Why there is no hedge, when the list is the reason, in the words of the report.

    Only the markets the list has at the promotion's own book count: a bet is made in
    no other, so no other needs a hedge. So do only the sports it is valued in: an Early
    Win makes no bet in a sport it was not measured for. A promotion whose hedges go to no
    book has none whatever the list says, and the report says why.
    """
    other = promotion.hedge_book
    if other is None:
        return None
    used = [
        (sport, market)
        for sport in promotion.valued_sports
        for market in markets
        if offered.offers(promotion.book, sport, market)
    ]
    missing = [pair for pair in used if not offered.offers(other, *pair)]
    if not missing:
        return None
    name = BOOK_NAMES.get(other, other)
    if len(missing) == len(used):
        return f"No hedge: {LIST_NAME} has none of these markets at {name}."
    return (
        f"No hedge: {name} does not price the other side of a bet that fits, in the markets "
        f"{LIST_NAME} has for it there."
    )


# What a boosted price is told beside the bets that fit a name given in part.
AMBIGUOUS = "Give enough of the name to tell them apart."


def _named(outcome: Outcome) -> str:
    """Whose bet an outcome is: the player and the side, or the team."""
    return f"{outcome.description}: {outcome.name}" if outcome.description else outcome.name


# The sides a market spells out. A team is named by a part of its name.
_SIDES = frozenset({"over", "under", "yes", "no"})


@dataclass(frozen=True)
class _Quote:
    """One book's ordinary price for the bet a boosted price names."""

    event: Event
    book: str
    # The book's name as the provider writes it, to show.
    title: str
    market: Market
    outcome: Outcome

    @property
    def draw(self) -> bool | None:
        return has_draw(self.event, self.market, self.outcome)


def _is_the_bet(promotion: BoostedPrice, outcome: Outcome) -> bool:
    """Whether a book's outcome is on the side and the line the promotion names."""
    wanted, shown = promotion.pick.casefold(), outcome.name.casefold()
    # A side is spelled out, where a team can be named by part of its name. "Over" is
    # never a part of a team's name, whatever the team is called.
    named = wanted == shown if _SIDES & {wanted, shown} else name_holds(shown, wanted)
    line = (
        outcome.point is None
        if promotion.point is None
        else outcome.point is not None and math.isclose(outcome.point, promotion.point)
    )
    return named and line


def _quotes(promotion: BoostedPrice, games: Sequence[Event]) -> list[_Quote]:
    """Every book's price for the promotion's bet, in the games and markets it names. A part
    of a name can fit more than one player, and the prices on each of them are here then. Of two
    teams, the one whose name is `closest` to what was typed is meant.

    The player is looked for among everyone the games have a price on, so that a son who has none
    at this line is not taken for his father."""
    quotes = [
        _Quote(event, book.book, book.title, market, outcome)
        for event in games
        for book in event.books
        for market in book.markets
        if market.key in promotion.market_keys
        for outcome in market.outcomes
        if _is_the_bet(promotion, outcome)
    ]
    if promotion.player is None:
        teams = closest(promotion.pick, {quote.outcome.name for quote in quotes})
        return [quote for quote in quotes if quote.outcome.name in teams]
    names = {
        outcome.description
        for event in games
        for book in event.books
        for market in book.markets
        for outcome in market.outcomes
        if outcome.description
    }
    fits = fitting(promotion.player, names)
    return [quote for quote in quotes if quote.outcome.description in fits]


def _ordinary(promotion: BoostedPrice, quotes: Sequence[_Quote]) -> list[tuple[str, float]]:
    """Each book's best price for the bet without the boost, the promotion's own book first. A
    book with none but two in one market is left out."""
    best: dict[str, tuple[str, float]] = {}
    for quote in quotes:
        if at_two_prices(quote.market, quote.outcome):
            continue
        price = max(quote.outcome.price, best.get(quote.book, ("", 0.0))[1])
        best[quote.book] = (quote.title, price)
    order = sorted(best, key=lambda book: (book != promotion.book, best[book][0].casefold()))
    return [best[book] for book in order]


def _elsewhere(promotion: BoostedPrice, quotes: Sequence[_Quote]) -> str:
    """What the books pay for the same bet without the boost, and which have it at two prices."""
    paid = _ordinary(promotion, quotes)
    prices = ", ".join(f"{title} {american_from_decimal(price):+d}" for title, price in paid)
    said = [f"Without the boost, the books read pay: {prices}."] if paid else []
    priced = {title for title, _ in paid}
    if twice := dict.fromkeys(quote.title for quote in quotes if quote.title not in priced):
        said.append(TWO_PRICES_NOT_COUNTED.format(books=", ".join(twice)))
    return " ".join(said)


def _break_even(promotion: BoostedPrice, quotes: Sequence[_Quote]) -> str:
    """Where the boosted price breaks even, beside the chances the ordinary prices imply.

    It is what can be said of a line with one side. An implied chance still holds the
    book's margin, so the true chance is lower than it by an amount that is not known.
    """
    said = f"The boosted price breaks even at a {1.0 / promotion.price:.1%} chance."
    implied = sorted(1.0 / price for _, price in _ordinary(promotion, quotes))
    if not implied:
        return said
    low, high = implied[0], implied[-1]
    spread = f"{low:.1%}" if math.isclose(low, high) else f"{low:.1%} to {high:.1%}"
    return f"{said} The prices without it imply {spread}, with each book's margin still in them."


def _boosted_game(  # noqa: PLR0913, PLR0917 - what `recommend` was given, passed on whole
    promotion: BoostedPrice,
    events: Mapping[str, Sequence[Event]],
    gone: Collection[str],
    missing: Collection[str],
    now: datetime,
    method: MarginMethod,
    offered: PaMarkets | None,
    pushes: PushLookup | None,
) -> Recommendation:
    """A boosted price on its one game, however many of its team's games are listed. One the
    odds provider no longer has is still its game: the bet does not pass to the team's next.

    `gone` has the ids of every such game, and `missing` of the one read for this promotion."""
    if not loggable(promotion.price):
        return Recommendation(
            promotion, remarks=(BOOST_PAST_THE_LOG.format(odds=f"{promotion.odds:+,.0f}"),)
        )
    if not promotion.dated:
        return Recommendation(promotion, remarks=(NO_DAY,))
    if offered is not None:
        left_out = offered.unlisted(promotion.book, promotion.sports, promotion.market_keys)
        if len(left_out) == len(promotion.market_keys):
            return Recommendation(promotion, remarks=(_none_listed_boost(promotion, left_out),))
    listed = [event for sport in promotion.sports for event in events.get(sport, ())]
    game = promotion.its_game(listed)
    if game is None:
        return Recommendation(promotion, remarks=(NO_GAME,))
    if game.started(now):
        return Recommendation(promotion, remarks=(KICKED_OFF,))
    found = _boosted(promotion, game, method, offered, pushes)
    lost = next((event for event in listed if event.event_id in missing), None)
    return _with_game_gone(found, lost, game if game.event_id in gone else None)


def _with_game_gone(found: Recommendation, lost: Event | None, off: Event | None) -> Recommendation:
    """A boosted price, with what to say of a game the odds provider no longer has: `lost` is the
    one that its own read asked for, and `off` the one it is on, whichever read found that."""
    if found.remarks != (NOT_FOUND,):
        # The read of the whole sport brought prices on its bet.
        if off is None:
            return found
        return replace(found, remarks=(*found.remarks, game_gone([off], GONE_CHECK)))
    if lost is None and off is not None and not off.books:
        lost = off
    # Otherwise prices on its game were read, and its bet is not among them.
    return found if lost is None else replace(found, remarks=(game_gone([lost], GONE_NO_PRICE),))


def _none_listed_boost(promotion: BoostedPrice, left_out: Sequence[tuple[str, str]]) -> str:
    """What a boosted price is told when the list has none of its markets at its book."""
    book = BOOK_NAMES.get(promotion.book, promotion.book)
    (sport,) = promotion.sports
    markets = ", ".join(market for _, market in left_out)
    return (
        f"Its market is not on {LIST_NAME} at {book} for {sport}: {markets}. Add it to "
        "pa-markets.toml once you have seen it offered there in Pennsylvania."
    )


def _boosted(
    promotion: BoostedPrice,
    game: Event,
    method: MarginMethod,
    offered: PaMarkets | None,
    pushes: PushLookup | None,
) -> Recommendation:
    """The promotion's own bet at its own price, against the books' fair chance for it."""
    quotes = _quotes(promotion, [game])
    if not quotes:
        return Recommendation(promotion, remarks=(NOT_FOUND,))
    # Part of a name can fit two players, or both teams. Their prices are not one bet's.
    fits = sorted({_named(quote.outcome) for quote in quotes})
    if len(fits) > 1:
        return Recommendation(
            promotion,
            remarks=(f"More than one bet fits what was entered: {', '.join(fits)}. {AMBIGUOUS}",),
        )
    # Which bet the boosted price is on, as a draw settles a moneyline one way at a book that
    # prices it and another way at one that does not. Its own book says, where it is read.
    own = [quote for quote in quotes if quote.book == promotion.book] or quotes
    draws = {quote.draw for quote in own}
    if len(draws) > 1 or None in draws:
        return Recommendation(promotion, remarks=(DRAW_AT_SOME, _elsewhere(promotion, quotes)))
    elsewhere = _elsewhere(promotion, [quote for quote in quotes if quote.draw in draws])
    if others := dict.fromkeys(quote.title for quote in quotes if quote.draw not in draws):
        elsewhere = f"{elsewhere} {DRAW_LEFT_OUT.format(books=', '.join(others))}"
    quotes = [quote for quote in quotes if quote.draw in draws]
    counted = _counted(quotes, method)
    if not counted:
        why = TOO_FAR if _too_far(quotes, method) else ONE_SIDED
        remarks = (why, elsewhere, _break_even(promotion, quotes))
        return Recommendation(promotion, remarks=remarks)
    chance = FairChance(
        sum(found.probability for found, _ in counted) / len(counted),
        len(counted),
        sum(found.estimated for found, _ in counted),
    )
    # The bet is shown in the market of the first book that prices it in full, or else
    # of the first book counted.
    _, quote = min(counted, key=lambda item: item[0].estimated)
    outcome = Outcome(
        quote.outcome.name, promotion.price, quote.outcome.point, quote.outcome.description
    )
    seen = max(other.market.updated for _, other in counted)
    push = None
    if pushes is not None:
        # The consensus of its own game is needed only to find a spread's game's own spread.
        spreads = family(quote.market.key) == SPREADS
        chances = fair_chances([quote.event], method) if spreads else {}
        push = GamePushes(pushes, chances).chance(quote.event, quote.market.key, outcome)
    leg = Leg(quote.event, promotion.book, quote.market.key, outcome, seen, chance, push)
    played = Position(
        promotion.max_stake, promotion.max_stake * (promotion.price - 1.0), -promotion.max_stake
    )
    value = played.expected_value(leg.probability, leg.push_chance)
    unhedged = Option((leg,), played.stake, value)
    hedged = _boosted_hedge(promotion, leg, played, quotes, offered)
    no_hedge = None
    if hedged is None:
        no_hedge = _why_no_hedge(promotion, unhedged, promotion.market_keys, offered)
    return Recommendation(promotion, unhedged, hedged, (elsewhere,), no_hedge)


def _counted(quotes: Sequence[_Quote], method: MarginMethod) -> list[tuple[BookChance, _Quote]]:
    """One fair chance for the bet from each book that gives one, in the order read.

    A book that shows the line in full, in any of the markets named, counts by that. A
    book that shows it with one side counts by an estimate, when it prices another line
    for the same player in full to take its margin from. A book with neither is left out.
    """
    counted: dict[str, tuple[BookChance, _Quote]] = {}
    for quote in quotes:
        book = quote.event.book(quote.book)
        found = book_chance(book, quote.market, quote.outcome, method) if book else None
        held = counted.get(quote.book)
        if found is not None and (held is None or (held[0].estimated and not found.estimated)):
            counted[quote.book] = (found, quote)
    return list(counted.values())


def _too_far(quotes: Sequence[_Quote], method: MarginMethod) -> bool:
    """Whether some book would give an estimate for the bet, if its line were not so far out."""
    for quote in quotes:
        book = quote.event.book(quote.book)
        if book and book_chance(book, quote.market, quote.outcome, method, max_gap=None):
            return True
    return False


def _boosted_hedge(
    promotion: BoostedPrice,
    leg: Leg,
    played: Position,
    quotes: Sequence[_Quote],
    offered: PaMarkets | None = None,
) -> Option | None:
    """The boosted bet with the other side staked at the book the promotion's hedges go to."""
    if _draw_open(promotion, leg):
        return None
    for quote in quotes:
        if quote.book != promotion.hedge_book:
            continue
        if offered is not None and not offered.offers(
            quote.book, quote.event.sport, quote.market.key
        ):
            continue
        other = opposite(quote.market, quote.outcome)
        if other is None or not loggable(other.price):
            continue
        chance = FairChance(1.0 - leg.probability, leg.chance.books, leg.chance.estimated)
        # The hedge is in the market that book prices it in, which need not be the
        # one the bet itself is shown in: each book is counted from any market named.
        hedge_leg = Leg(
            leg.event,
            quote.book,
            quote.market.key,
            other,
            quote.market.updated,
            chance,
            leg.push,
        )
        return _with_hedge(played, leg, hedge_leg, played.hedge(other.price))
    return None


def _hedge_leg(promotion: AnyPromotion, leg: Leg, offered: PaMarkets | None = None) -> Leg | None:
    """The opposite side of `leg` at the book hedges go to, if it offers the same line.

    The other side is looked for in every market of the leg's family there, so a bet on
    an alternate total can be hedged on that book's main total, and the other way
    round. Where it is in more than one, the longest price is taken, and none from a market
    that has it at two. There is none where a draw would lose either bet.
    """
    other = promotion.hedge_book
    if other is None or _draw_open(promotion, leg):
        return None
    event = leg.event
    wanted = _opposite_in(event, promotion.book, leg) or _opposite_in(event, other, leg)
    if wanted is None:
        return None
    found: tuple[Market, Outcome] | None = None
    for market in _family_markets(event, other, leg.market):
        if offered is not None and not offered.offers(other, event.sport, market.key):
            continue
        for outcome in market.outcomes:
            if (
                _same_bet(outcome, wanted)
                and loggable(outcome.price)
                and not at_two_prices(market, outcome)
                and (found is None or outcome.price > found[1].price)
            ):
                found = (market, outcome)
    if found is None:
        return None
    market, outcome = found
    # The two sides cover every result but a push, which is one on both, so the hedge wins
    # when the bet loses.
    chance = FairChance(1.0 - leg.probability, leg.chance.books, leg.chance.estimated)
    return Leg(event, other, market.key, outcome, market.updated, chance, leg.push)


def _draw_open(promotion: AnyPromotion, leg: Leg) -> bool:
    """Whether a draw would lose the bet or its hedge, or may."""
    return any(draw is not False for draw in _draws(promotion, leg))


def _draws(promotion: AnyPromotion, leg: Leg) -> set[bool | None]:
    """Whether a bet's line prices the draw, as `has_draw` finds it, at the promotion's own book
    and at the one its hedges go to. Empty when they go to none."""
    other = promotion.hedge_book
    if other is None:
        return set()
    return {
        has_draw(leg.event, market, leg.outcome)
        for book in (promotion.book, other)
        for market in _family_markets(leg.event, book, leg.market)
    }


def _family_markets(event: Event, book_key: str, market_key: str) -> list[Market]:
    """A book's markets in the same family as `market_key`: the market and its alternates."""
    book = event.book(book_key)
    wanted = family(market_key)
    return [market for market in (book.markets if book else ()) if family(market.key) == wanted]


def _opposite_in(event: Event, book_key: str, leg: Leg) -> Outcome | None:
    """The other side of the leg's line, from a market of its family where a book shows
    both. Which side is opposite is the book's own say: the other team at the
    other sign for a spread, the other of over and under at the same number for a total. Its
    price is not looked at here, so the side may be there at two."""
    return next(
        (
            other
            for market in _family_markets(event, book_key, leg.market)
            for outcome in market.outcomes
            if _same_bet(outcome, leg.outcome)
            for other in on_line(market, outcome)
            if other.name != outcome.name
        ),
        None,
    )


def _same_bet(outcome: Outcome, other: Outcome) -> bool:
    """Whether two outcomes are the same bet: the same side, line and player."""
    return (outcome.name, outcome.point, outcome.description) == (
        other.name,
        other.point,
        other.description,
    )


def _parlay_recommendation(
    promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg], players: Players | None = None
) -> Recommendation:
    """The best parlay for the promotion, at the number of legs that is worth the most.

    A boost that grows with the legs is tried at each number of legs it gives a boost
    for. Each leg added raises the boost and lowers the chance that the parlay wins, so
    the best number depends on the prices, and the report says which was taken and what
    each was worth.
    """
    if isinstance(promotion, ParlayInsurance):
        return _or_too_long(
            promotion, legs, promotion.legs, _best_parlay(promotion, legs, promotion.legs)
        )
    # A parlay boost also lists same-game parlays to look up at the book, unless it is for
    # parlays across games alone.
    same_game = _same_game(promotion, legs, players)
    if promotion.parlay_type == "same_game":
        if same_game:
            only = SAME_GAME_ONLY
            if promotion.sgp_plus:
                only = SAME_GAME_OR_PLUS.format(name=sgp_plus.NAMES[promotion.book])
            return Recommendation(promotion, remarks=(only,), same_game=same_game)
        # Another sport's parlays are fewer than an NFL game's, so this says which.
        fewer = tuple(LEFT_OUT[sport] for sport in promotion.sports if sport in LEFT_OUT)
        return Recommendation(promotion, remarks=(_none_of_one_game(promotion), *fewer))
    if not promotion.open_ended:
        ((count, _),) = promotion.schedule
        found_one = _or_too_long(promotion, legs, count, _best_parlay(promotion, legs, count))
        return replace(found_one, same_game=same_game)
    tried = [(count, _best_parlay(promotion, legs, count)) for count, _ in promotion.schedule]
    found = [option for _, option in tried if option is not None]
    if not found:
        fewest = min(count for count, _ in promotion.schedule)
        return replace(_or_too_long(promotion, legs, fewest, None), same_game=same_game)
    # The fewest legs win a tie: a shorter parlay is less to get right.
    best = max(found, key=lambda option: option.expected_value)
    by_legs = tuple(
        (count, None if option is None else option.expected_value) for count, option in tried
    )
    return Recommendation(promotion, best, by_legs=by_legs, same_game=same_game)


def _or_too_long(
    promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg], count: int, option: Option | None
) -> Recommendation:
    """The recommendation of `option`, the best parlay of `count` legs, or, when there is none
    because even the shortest parlay of that many is past the longest odds the bet log takes
    (`LONGEST_PRICE`), none with a remark that says so."""
    if option is not None or not _too_long(promotion, legs, count):
        return Recommendation(promotion, option)
    return Recommendation(promotion, remarks=(TOO_LONG_TO_LOG.format(legs=count),))


def _too_long(promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg], count: int) -> bool:
    """Whether the shortest parlay of `count` legs, one from each game, at the promotion's
    shortest leg or longer, pays more than the bet log takes."""
    floor = promotion.min_leg_price
    shortest: dict[str, float] = {}
    for leg in legs:
        if floor is None or leg.price >= floor:
            game = leg.event.event_id
            shortest[game] = min(leg.price, shortest.get(game, leg.price))
    if len(shortest) < count:
        return False
    return math.prod(sorted(shortest.values())[:count]) > LONGEST_PRICE


def _same_game(
    promotion: ParlayBoost, legs: Sequence[Leg], players: Players | None
) -> tuple[SameGameParlay, ...]:
    """The same-game parlays to look up for a parlay boost, unless it takes none, and after
    them the SGP+ or SGPx, where it takes those."""
    if promotion.parlay_type == "across_games":
        return ()
    return (
        *candidates(promotion, legs, players),
        *sgp_plus.candidates(promotion, legs, players),
    )


def _with_parlays(
    found: Recommendation, promotion: ProfitBoost, legs: Sequence[Leg], players: Players | None
) -> Recommendation:
    """A profit boost that takes a parlay as well as a single: the better of the two.

    The single is the best one, as for any profit boost, and keeps its hedge, since a
    parlay gets none. The parlay is the best of two legs or more, as a parlay boost of
    the same boost finds it, and its same-game parlays are listed to look up. On a tie
    the single wins: it is less to get right.
    """
    parlay = promotion.as_parlay()
    same_game = _same_game(parlay, legs, players)
    tried: list[tuple[int, Option | None]] = [(1, found.unhedged)]
    if parlay.parlay_type != "same_game":
        tried += [(count, _best_parlay(promotion, legs, count)) for count, _ in parlay.schedule]
    options = [option for _, option in tried if option is not None]
    if len(tried) == 1 or not options:
        return replace(found, same_game=same_game)
    best = max(options, key=lambda option: option.expected_value)
    by_legs = tuple(
        (count, None if option is None else option.expected_value) for count, option in tried
    )
    return replace(found, unhedged=best, by_legs=by_legs, same_game=same_game)


def boost_at(promotion: ParlayBoost | ProfitBoost, legs: int) -> float:
    """The boost, as a percentage, for a bet of this many legs: 0 where it gives none.

    A parlay that pushes have shortened gets the one for the legs it has left. A profit boost
    that takes a parlay as well as a single is the same at any number of legs, one included.
    """
    if legs < 1:
        return 0.0
    if isinstance(promotion, ProfitBoost):
        return promotion.boost
    return promotion.boost_for(legs) or 0.0


@dataclass(frozen=True)
class _Terms:
    """What a promotion's parlays of one number of legs are valued by, worked out once for a
    search."""

    promotion: ParlayBoost | ParlayInsurance
    # The boost as a share for each number of legs left once some have pushed, from none to
    # every one. Empty for parlay insurance.
    boosts: tuple[float, ...]
    # Whether any leg there is to choose from has a chance of a push to count.
    can_push: bool

    @classmethod
    def of(
        cls, promotion: ParlayBoost | ParlayInsurance | ProfitBoost, legs: Iterable[Leg], count: int
    ) -> _Terms:
        can_push = any(leg.push_chance > 0.0 for leg in legs)
        if isinstance(promotion, ParlayInsurance):
            return cls(promotion, (), can_push)
        boosts = tuple(boost_at(promotion, left) / 100.0 for left in range(count + 1))
        parlay = promotion.as_parlay() if isinstance(promotion, ProfitBoost) else promotion
        return cls(parlay, boosts, can_push)


def _best_parlay(
    promotion: ParlayBoost | ParlayInsurance | ProfitBoost, legs: Sequence[Leg], count: int
) -> Option | None:
    """The best parlay of `count` legs with one leg from each of its games.

    A book prices several legs from one game as a whole, so a same-game parlay is not
    tried here: `sportstools.promos.same_game` finds pairs to look up at the book instead.
    Every parlay is tried when there are few enough to try, which covers a parlay of two
    or three legs on a full slate. Beyond that the result is a search and not a proof:
    see `_search`. A profit boost that takes parlays is tried as one of these is.
    """
    terms = _Terms.of(promotion, legs, count)
    floor = terms.promotion.min_leg_price
    by_game: dict[str, list[Leg]] = {}
    for leg in legs:
        if floor is None or leg.price >= floor:
            by_game.setdefault(leg.event.event_id, []).append(leg)
    if len(by_game) < count:
        return None
    most = max(len(options) for options in by_game.values())
    if math.comb(len(by_game), count) * most**count <= MAX_PARLAYS_TRIED:
        return _best_of(
            terms,
            (
                parlay
                for games in combinations(by_game.values(), count)
                for parlay in product(*games)
            ),
        )
    return _search(terms, by_game, count)


def _search(terms: _Terms, by_game: Mapping[str, Sequence[Leg]], count: int) -> Option | None:
    """A good parlay, found without trying them all.

    A climb starts from one leg of each game, takes the best parlay of those, and swaps
    one leg for any other for as long as a swap helps. When no single swap helps it
    tries a pair: one leg for any other, and a second leg for another in its own game.
    The starting parlay can be outside the promotion's odds limits, so a swap helps
    first by bringing the price closer to the limits and only then by raising the
    expected value. A climb that ends outside the limits finds nothing.

    One climb can stop short of the best parlay, so there are three, and the best
    result wins. They start from the legs that give the least away to the book, which
    is where a small boost belongs, from the longest legs and from the shortest. This
    is still a search: it usually finds the best parlay, and can miss it.
    """
    allowed = [leg for options in by_game.values() for leg in options]
    found = [
        _climb(terms, [max(options, key=start) for options in by_game.values()], allowed, count)
        for start in (_least_given_away, _longest, _shortest)
    ]
    inside = [candidate.option for candidate in found if candidate.outside == 0.0]
    return max(inside, key=lambda option: option.expected_value, default=None)


def _least_given_away(leg: Leg) -> float:
    return leg.return_with_push


def _longest(leg: Leg) -> float:
    return leg.price


def _shortest(leg: Leg) -> float:
    return -leg.price


def _climb(terms: _Terms, starts: Sequence[Leg], allowed: Sequence[Leg], count: int) -> _Candidate:
    """The parlay of `count` legs a climb from these legs, one from each game, ends on."""
    pool = sorted(starts, key=lambda leg: -leg.return_with_push)[: max(PARLAY_POOL, count)]
    best = max((_candidate(terms, legs) for legs in combinations(pool, count)), key=_rank)
    while True:
        better = _better_by_one_swap(terms, best, allowed) or _better_by_two_swaps(
            terms, best, allowed
        )
        if better is None:
            return best
        best = better


def _best_of(terms: _Terms, parlays: Iterable[tuple[Leg, ...]]) -> Option | None:
    """The best of these parlays whose price is inside the promotion's odds limits."""
    best: _Candidate | None = None
    for legs in parlays:
        candidate = _candidate(terms, legs)
        if candidate.outside == 0.0 and (best is None or candidate.value > best.value):
            best = candidate
    return None if best is None else best.option


class _Candidate(NamedTuple):
    """A parlay the search is looking at, which may be outside the promotion's odds limits."""

    legs: tuple[Leg, ...]
    stake: float
    # The expected profit in dollars.
    value: float
    # How far the parlay's price is outside the limits, as a ratio in logs. Zero is inside.
    outside: float

    @property
    def option(self) -> Option:
        """The parlay as a use of the promotion, its legs in order. Made only for one that is
        kept, since a search looks at a great many."""
        return Option(tuple(sorted(self.legs, key=_order)), self.stake, self.value)


def _rank(candidate: _Candidate) -> tuple[float, float]:
    """Closer to the odds limits is better, and then a higher expected value."""
    return (-candidate.outside, candidate.value)


def _better_by_one_swap(
    terms: _Terms, current: _Candidate, allowed: Sequence[Leg]
) -> _Candidate | None:
    """The best parlay that differs from `current` in one leg, if any beats it."""
    best: _Candidate | None = None
    legs = current.option.legs
    for index in range(len(legs)):
        others = legs[:index] + legs[index + 1 :]
        taken = {leg.event.event_id for leg in others}
        for leg in allowed:
            if leg.event.event_id in taken:
                continue
            candidate = _candidate(terms, (*others, leg))
            if _rank(candidate) > _rank(best or current):
                best = candidate
    return best


def _better_by_two_swaps(
    terms: _Terms, current: _Candidate, allowed: Sequence[Leg]
) -> _Candidate | None:
    """The best parlay that swaps one leg for any other and a second within its own game.

    At the edge of the odds limits, a longer leg is only allowed if another gets shorter,
    which no single swap can do.
    """
    best: _Candidate | None = None
    legs = current.option.legs
    for first, second in permutations(range(len(legs)), 2):
        others = tuple(leg for index, leg in enumerate(legs) if index not in (first, second))
        taken = {leg.event.event_id for leg in others}
        same_game = [leg for leg in allowed if leg.event.event_id == legs[second].event.event_id]
        taken.add(legs[second].event.event_id)
        for leg in allowed:
            if leg.event.event_id in taken:
                continue
            for other in same_game:
                candidate = _candidate(terms, (*others, leg, other))
                if _rank(candidate) > _rank(best or current):
                    best = candidate
    return best


def _candidate(terms: _Terms, legs: tuple[Leg, ...]) -> _Candidate:
    prices = [leg.price for leg in legs]
    price = valuation.parlay_price(prices)
    stake, value = _parlay_value(terms, legs, prices, price)
    return _Candidate(legs, stake, value, _outside(terms.promotion, price))


def _outside(promotion: ParlayBoost | ParlayInsurance, price: float) -> float:
    low = promotion.min_price
    high = LONGEST_PRICE if promotion.max_price is None else min(promotion.max_price, LONGEST_PRICE)
    if low is not None and price < low:
        return math.log(low / price)
    if high is not None and price > high:
        return math.log(price / high)
    return 0.0


def _parlay_value(
    terms: _Terms, legs: Sequence[Leg], prices: Sequence[float], price: float
) -> tuple[float, float]:
    """The stake for a parlay and its expected value, with the chance that its legs push.

    A parlay with no leg that can push is valued without a look at the ways to push. The
    stake and the odds limits go by the whole parlay, which is what is placed.
    """
    promotion = terms.promotion
    chances = [leg.probability for leg in legs]
    pushes = [leg.push_chance for leg in legs] if terms.can_push else ()
    if isinstance(promotion, ParlayInsurance):
        stake = promotion.max_stake
        if any(pushes):
            return stake, valuation.parlay_insurance_with_pushes(
                stake, prices, chances, pushes, promotion.refund_value
            )
        return stake, valuation.parlay_insurance(stake, prices, chances, promotion.refund_value)
    # The legs are always a number the promotion gives a boost for.
    boost = terms.boosts[-1]
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    if any(pushes):
        return stake, valuation.parlay_boost_with_pushes(
            stake, prices, chances, pushes, terms.boosts, promotion.max_extra
        )
    return stake, valuation.parlay_boost(stake, prices, chances, boost, promotion.max_extra)
