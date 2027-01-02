"""The pages that show a report's own lines: promotions, smart bets, the bet log, the backtest
and exposure.

Each page carries the lines the command line prints for the same report, as an outline,
so the web app words nothing and works nothing out. What the pages add is where the
prices stand, because the web app never reads them unasked: a read costs credits.

The pages hold the owner's own promotions, bets and bankroll, and the exposure page his
leagues as well. They are sent to the browser and stored nowhere.
"""

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints

from sportstools.api.schemas import LeagueOut, Schema, TableOut, Weeks, league_out
from sportstools.backtest.page import BacktestRun
from sportstools.bets import report as bets_report
from sportstools.bets import summary as bets_summary
from sportstools.bets.bankroll import Standing
from sportstools.bets.closing import TWO_ON_ONE_GAME, Target
from sportstools.bets.commands import (
    Anyway,
    Due,
    Fields,
    Link,
    LoggedBets,
    MatchFields,
    Namesakes,
    NewLeg,
    Placed,
    ToMatch,
    When,
    close_at_stake,
    logged_already,
    names,
    next_up,
    on_same_side,
    player_to_name,
    smart_bet_values,
    to_match,
)
from sportstools.bets.log import cells, known_by, version
from sportstools.bets.models import TEAM_MARKETS, Bet
from sportstools.bets.report import log_unread
from sportstools.bets.steps import Steps
from sportstools.bets.summary import YearSummary
from sportstools.betting import check_same_game
from sportstools.exposure import report as exposure_report
from sportstools.exposure.tally import Exposure
from sportstools.odds.consensus import alternate_line
from sportstools.odds.models import MONEYLINE, SPREADS, TOTALS, LogBook, Usage
from sportstools.odds.the_odds_api import API_KEY_SETTING, NFL, ODDS_MAX_AGE
from sportstools.outline import Item, nest
from sportstools.places import WEB_APP
from sportstools.promos import report as promos_report
from sportstools.promos.models import PENNSYLVANIA, AnyPromotion, ParlayBoost
from sportstools.promos.plays import Kind, not_logged, plays, same_game_play, smart_play
from sportstools.promos.report import (
    PromoReport,
    age,
    american,
    game,
    pair_name,
    usage_note,
    when,
)
from sportstools.promos.same_game import SameGameCheck, check_version
from sportstools.review import report as review_report
from sportstools.review.layout import Layout, TeamLayout
from sportstools.review.season import SeasonReview, TeamReview
from sportstools.sleeper.models import League
from sportstools.smart_bets import report as smart_bets_report
from sportstools.smart_bets.finder import SmartBet
from sportstools.smart_bets.report import SmartBetReport

BACKTEST_HOW = (
    "The backtest replays past seasons week by week, from only what was known before "
    "each week, and checks the projections and the start/sit confidence against what "
    "happened. It uses nflverse's public results and made-up leagues, not your own.",
    "A run from this page uses the defaults: the latest season and the one before, "
    "standard scoring with half a point for each reception. For other seasons, scoring "
    "or one of your leagues, run `sportstools backtest` with its options; the page "
    "shows the last run from either.",
)

NOT_READ = (
    "Prices have not been read. Opening this page never reads them, because a read can "
    "cost credits: press the button when you want them."
)
NO_KEY = (
    f"No API key for The Odds API is set, so prices cannot be read. Add {API_KEY_SETTING} "
    "to .env and start the service again."
)
NOTHING_TO_READ = "No promotion is active, so there are no prices to read."
# On the Smart bets page, for a sport with none of its markets on the Pennsylvania markets
# list. The page's summary says why, and how one is added.
NO_MARKET_TO_READ = "There are no prices to read for this sport."
# What the form under a smart bet says when the list gives no stake to start from: a limit
# leaves nothing for the bet, or with no bankroll rules its stake is a share of a bankroll.
NO_STAKE = "The list gives no stake in dollars for this bet, so fill in the one you placed."
# What it says of an open bet on the same side that may be for something else, by its note or
# by how it was placed.
SAME_SIDE = (
    "Bet #{id} in your log is on the same side and line at the same book, {how}. "
    "If it is this bet, do not log it again."
)
# What a bet log that could not be read means for the Promotions page, and for one same-game
# parlay there, as `log_unread` says it.
NO_BET_LOOKED_FOR = (
    "no bet on this page is looked for in it, and one you have logged already is shown as if "
    "you had not"
)
MAY_BE_LOGGED = "this parlay may be in it already"
REUSED = (
    f"Prices under {ODDS_MAX_AGE / 60:g} minutes old are reused, so reading again now "
    "costs nothing."
)
# With the moneylines, spreads and totals due kept, but not the games of every player prop
# due, whose button says what reading them could cost.
MAIN_REUSED = (
    f"Prices under {ODDS_MAX_AGE / 60:g} minutes old are reused, so reading the moneylines, "
    "spreads and totals again now costs nothing. Reading the player props as well still "
    "costs credits."
)


Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Figure = Annotated[float, Field(allow_inf_nan=False)]


class ItemOut(Schema):
    """A line of a report, with the lines the command line indents under it."""

    text: str
    items: list[ItemOut]


class PricesOut(Schema):
    """Where a page's prices stand. Only the page's button reads them."""

    # Whether the page holds prices.
    read: bool
    # What to say about them: their age, what a read costs, the credits left.
    lines: list[str]
    # Whether the button can read prices now: there is a key and something to read.
    can_read: bool
    # What a read costs, in credits of The Odds API. 0 when recent prices are reused.
    credits: int
    # What each game whose player props or alternate lines are read adds to `credits`,
    # when the games cannot be counted before the read. 0 when `credits` is the whole cost.
    per_game: int = 0


class SameGameOut(Schema):
    """A same-game parlay listed under a parlay boost, whose price the owner can check."""

    # Where the promotion it is listed under is in the page's `promotions`.
    section: int
    promotion: str
    # Its number in the report, from 1.
    number: int
    # The parlay as the report names it, such as Kansas City Chiefs -6.5 + Under 47.5.
    pair: str
    # The odds provider's id of each game it is on, its own first and then those an SGP+ or
    # SGPx takes its other legs from. They tell two of one name apart, as when two teams meet
    # twice, and the page sends them back with a price to check or a bet to log.
    games: list[str]
    # Changes when new prices, other terms of its promotion or a game that moved can change what
    # a check of it says. A check carries it too, so the page can tell one that no longer holds.
    version: str
    # That it is in the log already for this promotion. None when it is not.
    logged: str | None


class ToLogOut(Schema):
    """A bet a report lists, with what the form that logs it starts from."""

    # The bet in words, without its price, such as Dallas Cowboys moneyline at FanDuel.
    bet: str
    # A short hash of the bet, which the form sends back, so a bet the report no longer
    # lists is not logged from it.
    version: str
    # The report's price in American odds and its stake in dollars, each as the text of its
    # box, for the owner to change to what the app gave. The stake is "" when it gives none.
    odds: str
    stake: str
    # What pressing it does and does not do, and what the bet is logged as.
    says: list[str]
    # That the bet is in the log already, in place of the form. None when it is not.
    logged: str | None


class PlayOut(ToLogOut):
    """A bet recommended for a promotion, to log: its play, or its hedge."""

    # Where the promotion it is for is in the page's `promotions`, and which of the lines
    # right under that card's first the form goes beneath.
    section: int
    line: int
    promotion: str
    # "play" for the best play, "hedge" for the hedge, and "first" for the bet it hedges
    # when that is not the best play.
    kind: Kind


class NotLoggedOut(Schema):
    """Why a promotion's play has no form to log it."""

    section: int
    line: int
    text: str


class PromosPage(Schema):
    heading: str
    # One card for each promotion, in the order of the report, so that `entered` and each
    # same-game parlay's `section` name a card by its place.
    promotions: list[ItemOut]
    # The name of the promotion each of `promotions` is about, in the same order, by which
    # the page can take one out of the file.
    entered: list[str]
    remarks: list[str]
    notes: list[str]
    prices: PricesOut
    # The same-game parlays whose price can be checked. Empty when there are none.
    same_game: list[SameGameOut]
    # The bets recommended that can be logged once placed, and the plays that cannot be.
    # Both are empty until prices are read.
    plays: list[PlayOut]
    not_logged: list[NotLoggedOut]
    # That the bet log could not be read, so none of the bets above is known to be in it, and
    # why. None when it was read, and when the page has no bet to look for.
    log_unread: str | None


class PromoRemoveIn(Schema):
    """A promotion to take out of the promotions file, such as one that has been used."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[Words, Field(description="The promotion's name, as the page lists it.")]


class PromoChangedOut(Schema):
    """A promotion added to the file or taken out of it, in the engine's words."""

    lines: list[ItemOut]


class LogOut(Schema):
    """What to say, then the command that logs a bet once it is placed, and what the form
    that logs it from the page starts from."""

    text: str
    command: str
    # The price checked in American odds and the check's stake in dollars, each as the text
    # of its box, for the owner to change to what the app gave.
    odds: str
    stake: str
    # What pressing it does and does not do, and what of the promotion is logged with it.
    says: list[str]


class SameGameCheckOut(Schema):
    """What the price the owner typed is worth for a same-game parlay, with the boost."""

    # The lines the command line prints for the check, and that the bet log could not be read
    # when it could not.
    lines: list[ItemOut]
    worth_taking: bool
    # The `version` of the parlay as it was checked.
    version: str
    # When it is worth taking, how to log it once placed. None otherwise, and for one in the
    # log already.
    log: LogOut | None
    # That it is in the log already for this promotion. None when it is not.
    logged: str | None


class SameGameLogIn(Schema):
    """A same-game parlay to log: the one the page names, as the owner placed it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    promotion: Annotated[str, Field(min_length=1, description="The promotion's name.")]
    number: Annotated[
        int, Field(ge=1, description="The same-game parlay's number, as the page lists it.")
    ]
    pair: Annotated[
        str, Field(min_length=1, description="The pair the page named, to check it is the same.")
    ]
    # Left out by a page opened before the service gave them.
    games: Annotated[
        list[str] | None,
        Field(description="The pair's `games` as the page has them, to check they are the same."),
    ] = None
    odds: Annotated[
        Figure, Field(description="American odds as the app gave them, before the boost.")
    ]
    stake: Annotated[Figure, Field(description="The stake in dollars, as placed.")]


class ListedIn(Schema):
    """A bet a page lists, to log as the owner placed it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Annotated[
        str,
        Field(
            min_length=1,
            description=(
                "The bet's version, as the page showed it. One no longer listed is not logged."
            ),
        ),
    ]
    odds: Annotated[
        Figure, Field(description="American odds as the app gave them, before any profit boost.")
    ]
    stake: Annotated[Figure, Field(description="The stake in dollars, as placed.")]


class PlayLogIn(ListedIn):
    """A bet the Promotions page recommends, to log as the owner placed it."""

    promotion: Annotated[str, Field(min_length=1, description="The promotion's name.")]


class SmartBetLogIn(ListedIn):
    """A bet the Smart bets page lists, to log as the owner placed it."""

    sport: Annotated[
        str, Field(min_length=1, description="The sport it is listed under, by its key.")
    ]


class SportOut(Schema):
    """A sport the Smart bets page can show."""

    # The odds provider's key for it, which the page asks for it by.
    key: str
    # As the page names it, such as College football.
    name: str


class SmartBetsPage(Schema):
    heading: str
    # The sport the page is about, by its key, and those to choose from, itself included.
    sport: str
    sports: list[SportOut]
    summary: list[str]
    bets: list[ItemOut]
    # What the form under each of `bets` starts from, in the same order.
    to_log: list[ToLogOut]
    notes: list[str]
    prices: PricesOut


class MatchOut(Schema):
    """What the form under an open bet asks for to match it, or a parlay's next leg, to its
    game, as `sportstools bets link` or `bets leg` would."""

    # "bet" to match the bet itself, as `bets link` does, or "leg" to match a parlay's next
    # leg, as `bets leg` does.
    kind: Literal["bet", "leg"]
    # For a bet: whether it still needs its line, and its player, which the form asks for.
    line: bool
    player: bool
    # For a leg: its number, and how many legs the parlay has. `legs` is None when the
    # parlay was logged without its count, which the form then asks for.
    leg: int | None
    legs: int | None
    # For a leg: the parlay's sport, by the odds provider's name for it, which the leg is in
    # unless the form gives it another.
    sport: str | None


def match_out(needed: ToMatch | None) -> MatchOut | None:
    """What matching a bet asks for, as the engine works it out. None for nothing to match."""
    if needed is None:
        return None
    return MatchOut(
        kind="bet" if needed.leg is None else "leg",
        line=needed.line,
        player=needed.player,
        leg=needed.leg,
        legs=needed.legs,
        sport=needed.sport,
    )


class SettledOut(Schema):
    """How a settled bet ended, as the log has it, which the form that changes its result
    starts from."""

    result: Literal["won", "lost", "push", "void", "cash_out"]
    # What the book paid back, stake included, when it was given, as a cash-out's always
    # is. None when it is worked out from the odds.
    payout: float | None


class BetDetailsOut(Schema):
    """A bet's details as the log has them, which the form that corrects them starts from:
    each as the text of its box, and "" for one the bet does not have."""

    book: LogBook
    pick: str
    player: str
    point: str
    odds: str
    stake: str
    boost: str
    boost_cap: str
    bonus_bet: bool
    # The day and the time it was placed, in Eastern time, which the form has a box each for.
    placed_day: str
    placed_time: str
    note: str
    # Whether a bet in its market can be on a player, and have a line.
    takes_player: bool
    takes_line: bool
    # What changing the book, the pick, the line or the player does to its closing price, or
    # None for a bet without one.
    closing: str | None


class BetItemOut(Schema):
    id: int
    # A short hash of the bet's row in the log, which a form under the bet sends back, so a
    # bet changed after the page loaded is not changed again from it.
    version: str
    # Whether the bet is still to be settled.
    open: bool
    # How it ended, or None while it is open.
    settled: SettledOut | None
    item: ItemOut
    # What the form that corrects it starts from.
    details: BetDetailsOut
    # What matching it to its game asks for, or None when matching would give it no
    # closing price, or it has nothing left to match.
    match: MatchOut | None
    # Whether naming its player, as `bets player` does, is what it still needs before it
    # can get a closing price: a prop matched to its game without one.
    name_player: bool


class ClosingOut(Schema):
    """Where the open bets' closing prices stand, and what reading them now would cost.

    The page reads them only when one of its buttons is pressed, since a read costs
    credits: Read closing prices reads the moneylines, spreads and totals due, as `bets
    close` does, and Read all closing prices the player props and alternate lines as well,
    as `bets close --props` does.
    """

    # What is due, and why a read cannot be made or what credits are left, in sentences.
    lines: list[str]
    # Whether a read can be made now: there is a key, and a bet or a leg is due.
    can_read: bool
    # Whether a moneyline, a spread or a total is due, and what reading them costs now, in
    # credits. 0 when the prices kept from the last ten minutes are reused.
    main: bool
    credits: int
    # Whether a player prop or an alternate line is due, and the most reading them as well
    # adds to `credits`.
    props: bool
    prop_credits: int


class BetsPage(Schema):
    heading: str
    # What to say in place of the log, such as that there is none yet.
    notice: str | None
    sections: list[ItemOut]
    open: str | None
    # The closing prices, or None when no open bet can be given one, now or later.
    closing: ClosingOut | None
    bets: list[BetItemOut]
    notes: list[str]


# The Bets page's buttons and forms, where the command line names its commands: Read
# closing prices and Read all closing prices (web/src/ClosingPrices.tsx), and the forms
# under a bet (web/src/MatchForms.tsx and web/src/CorrectBet.tsx).
BETS_PAGE = Steps(
    close="Press Read closing prices",
    close_props="Press Read all closing prices",
    match_rest="Match the rest under the bet",
    needs=(
        "a moneyline, a spread, a total, an alternate line or a player prop matched to its "
        "game, looked up by team as it is added or matched under the bet later, or a parlay "
        "whose legs are matched under it"
    ),
    settle="Settle each one under it on the Log tab to record how it ended.",
    correct="Correct bet, under the bet",
)

# Elsewhere in the web app, such as among the open bets on the Exposure page, each of
# those steps is taken on the Bets page.
OTHER_PAGES = Steps(
    close=f"{BETS_PAGE.close} on the Bets page",
    close_props=f"{BETS_PAGE.close_props} on the Bets page",
    match_rest="Match the rest on the Bets page",
    needs=(
        "a moneyline, a spread, a total, an alternate line or a player prop matched to its "
        "game, or a parlay whose legs are matched, on the Bets page"
    ),
    settle="Settle each one on the Bets page to record how it ended.",
    correct="Correct bet, on the Bets page",
)


# What a refusal of a bet asks the owner to change, and the line on its closing price
# names, by the boxes of the Bets page's Add a bet form (web/src/BetForms.tsx), where the
# command line names its options. The form joins a day and a time typed in boxes of their
# own, so a time with no day comes alone.
BET_FORM = Fields(
    placed=When("Day placed", "Time placed"),
    kickoff=When("Day of the game", "Kickoff time"),
    line="Fill in Line, such as -6.5.",
    market="Market name",
    check="the name",
    unmatched="pick In my own words for the game instead",
    after_kickoff=(
        "Pick In my own words for the game instead. If it was placed before kickoff, fill "
        "in Day placed, Time placed and Day of the game."
    ),
    confirm_day=(
        "fill in Day of the game with {day} to confirm it. If not, pick In my own words for "
        "the game instead."
    ),
    match_bet=(
        "It will not get a closing price until it is matched to its game. Match it under "
        "the bet, in the list below."
    ),
    match_legs=(
        "It can get a closing price once each leg is matched to its game. Match them one at "
        f"a time under the bet, in the list below. {TWO_ON_ONE_GAME}"
    ),
    name_player=(
        "It will not get a closing price until its player is named. Name the player under "
        "the bet, in the list below."
    ),
    anyway=Anyway(
        match_bet=(
            "Match it to its game all the same under the bet, in the list below, so {counted} "
            "it there."
        ),
        match_legs=(
            "Match each leg to its game all the same, one at a time under the bet, in the list "
            "below, so {counted} all its games."
        ),
        name_player=(
            "Name its player all the same under the bet, in the list below, so exposure counts "
            "it on the player."
        ),
    ),
    steps=BETS_PAGE,
)

# What the form under a bet asks for when a refusal names a field: Match to its game, which
# matches a bet logged in the owner's own words (web/src/MatchForms.tsx). It names its own
# boxes, where `bets link` names its options. The game's day is a box of its own, with no
# time beside it, and the time a bet was placed is taken from the log, which Correct bet
# corrects.
LINK_FORM = MatchFields(
    placed=BET_FORM.placed,
    kickoff=When("Day of the game"),
    line=BET_FORM.line,
    market=BET_FORM.market,
    check=BET_FORM.check,
    unmatched="the bet stays in your own words, without a closing price",
    after_kickoff=(
        "It stays in your own words, without a closing price. If it was placed before "
        "kickoff, correct its time with Correct bet and match it again."
    ),
    confirm_day=(
        "fill in Day of the game with {day} to confirm it. If not, it stays in your own "
        "words, without a closing price."
    ),
    match_bet=BET_FORM.match_bet,
    match_legs=BET_FORM.match_legs,
    # Said under the bet, where the form that names the player appears.
    name_player="It will not get a closing price until its player is named. Name it below.",
    anyway=replace(
        BET_FORM.anyway,
        name_player="Name its player all the same below, so exposure counts it on the player.",
    ),
    steps=BETS_PAGE,
    side="Fill in Pick with one of the teams.",
    player="Fill in Player with the player's full name.",
    legs="fill in Legs with how many legs bet #{id} has, so it is known when all are in",
    leg_market=(
        "a leg is a moneyline, a spread, a total, an alternate spread or total or a player "
        "prop with its Player, the markets that can get a closing price, and {market} with no "
        "Player is none of them"
    ),
)

# The same for Match a leg, which matches a parlay's next leg, as `bets leg` does. A leg no
# game fits is not kept.
LEG_FORM = replace(
    LINK_FORM,
    check="the name and Sport",
    unmatched="the leg goes unmatched, and the parlay gets no closing price",
    after_kickoff=(
        "The leg goes unmatched, and the parlay gets no closing price. If the parlay was "
        "placed before kickoff, correct its time with Correct bet and match the leg again."
    ),
    confirm_day=(
        "fill in Day of the game with {day} to confirm it. If not, the leg goes unmatched, "
        "and the parlay gets no closing price."
    ),
)


# What logging a bet from the Promotions page says of its closing price. The bet is on its
# game already, so nothing is left to match, and each step is on the Bets page.
PLAY_FORM = replace(
    BET_FORM,
    name_player=(
        "It will not get a closing price until its player is named. Name the player under the "
        "bet, on the Bets page."
    ),
    steps=OTHER_PAGES,
)


class BetIn(Schema):
    """A bet the owner has placed, to log as `sportstools bets add` would.

    Each field but `form_id` is the option of the same name. Give `game` or `event`, not
    both. A refusal names the Add a bet form's boxes, as `BET_FORM` does, which is where it is
    read.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    book: Annotated[LogBook, Field(description="The book it was placed at.")]
    sport: Annotated[
        Words,
        Field(description="The odds provider's name for the sport, such as basketball_nba."),
    ] = NFL
    game: Annotated[
        Words | None,
        Field(description="Part of a team's name, to look the game up at the odds provider."),
    ] = None
    event: Annotated[
        Words | None, Field(description="The game in your own words, without a lookup.")
    ] = None
    kickoff: Annotated[
        Words | None,
        Field(description="With event, when the game starts; with game, the day of the game."),
    ] = None
    market: Annotated[
        Words,
        Field(
            description=(
                "h2h, spreads, totals, alternate_spreads, alternate_totals, parlay, or "
                "another name."
            )
        ),
    ]
    pick: Annotated[Words, Field(description="The side: a team, over or under.")]
    player: Annotated[Words | None, Field(description="For a player prop, the player.")] = None
    point: Annotated[Figure | None, Field(description="The line, such as -6.5 or 44.5.")] = None
    legs: Annotated[int | None, Field(ge=2, description="For a parlay, how many legs.")] = None
    odds: Annotated[Figure, Field(description="American odds as listed, before any boost.")]
    boost: Annotated[Figure | None, Field(description="A profit boost, in percent.")] = None
    boost_cap: Annotated[
        Figure | None, Field(description="The most the boost adds to a win, in dollars.")
    ] = None
    stake: Annotated[Figure, Field(description="The stake in dollars.")]
    bonus_bet: Annotated[bool, Field(description="Whether the stake was a bonus bet.")] = False
    placed: Annotated[
        Words | None, Field(description="When it was placed, in Eastern time. Now if left out.")
    ] = None
    note: Annotated[str, Field(description="Anything to remember about the bet.")] = ""
    form_id: Annotated[
        str | None,
        Field(
            pattern=r"^[0-9A-Za-z-]{16,64}$",
            description=(
                "A random id for this form as filled in, such as a UUID. The same form sent "
                "again with the same id is not logged again. Left out, it is."
            ),
        ),
    ] = None

    def placed_bet(self) -> Placed:
        """The bet as `bets add` takes it."""
        return Placed(**self.model_dump(exclude={"form_id"}))

    def form(self) -> str | None:
        """What this form is known by when it is sent again: a hash of its id and of all that
        was filled in, so the same id with anything else is another bet. The id is random, so
        the hash tells nothing of the bet. None without an id."""
        if self.form_id is None:
            return None
        # Only the fields that were sent, in the order of their names, so that a service updated
        # before the form came back, which may take a field more, still knows it.
        sent = json.dumps(self.model_dump(exclude_unset=True), sort_keys=True)
        return hashlib.sha256(sent.encode("utf-8")).hexdigest()

    def bet_known_by(self, bet: Bet) -> str:
        """What the bet this form logged is known by when the form is sent again, since its
        number in the log can become another bet's: a short hash of the bet, which tells
        nothing of it, as the form's id is mixed in."""
        return known_by(bet, self.form_id or "")


class SettleIn(Schema):
    """How a bet ended, to record as `sportstools bets settle` would, from the page that
    showed it: an open bet's result, or a settled bet's result changed, with the reason."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Annotated[
        str,
        Field(
            description=(
                "The bet's version, as the page showed it. A bet changed since is not settled."
            )
        ),
    ]
    result: Annotated[
        Literal["won", "lost", "push", "void", "cash_out"], Field(description="How it ended.")
    ]
    payout: Annotated[
        Figure | None,
        Field(
            description=(
                "What the book paid back, stake included. A cash-out needs it. Left out, it is "
                "worked out from the odds, or kept for a settled bet left with its result."
            )
        ),
    ] = None
    on: Annotated[
        Words | None,
        Field(
            description=(
                "When it settled, in Eastern time. If left out, now for an open bet, and when "
                "it settled before for a settled one."
            )
        ),
    ] = None
    # Only a change of a settled bet's result needs it, as `--reason` is needed, so it is
    # not required here: one left out is blank, which the engine refuses for a settled bet in
    # words that name no option, as it refuses a blank `--reason`.
    reason: Annotated[
        str,
        Field(
            description=(
                "Why a settled bet's result is changed, such as picked the wrong result, which "
                "a change needs. It is kept with the bet's earlier row. Left out for an open bet."
            )
        ),
    ] = ""


class LinkIn(Schema):
    """A bet in the log to match to its game, as `sportstools bets link` would.

    Each field is the option of the same name. A refusal names the Match to its game form's
    boxes, as `LINK_FORM` does.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    game: Annotated[
        Words, Field(description="Part of a team's name, to look the game up at the provider.")
    ]
    kickoff: Annotated[
        Words | None, Field(description="The day of the game, for a bet placed a while ago.")
    ] = None
    pick: Annotated[
        Words | None,
        Field(description="The side as the book names it, when the bet was logged otherwise."),
    ] = None
    player: Annotated[
        Words | None, Field(description="For a player prop logged without it, the player.")
    ] = None
    point: Annotated[Figure | None, Field(description="The line, for a bet logged without it.")] = (
        None
    )

    def link(self) -> Link:
        """The match as `bets link` takes it."""
        return Link(**self.model_dump())


class LegIn(Schema):
    """The next leg of a parlay in the log to match to its game, as `sportstools bets leg`
    would.

    Each field is the option of the same name. A refusal names the Match a leg form's
    boxes, as `LEG_FORM` does.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    game: Annotated[
        Words, Field(description="Part of a team's name, to look the game up at the provider.")
    ]
    kickoff: Annotated[
        Words | None, Field(description="The day of the game, for a parlay placed a while ago.")
    ] = None
    market: Annotated[
        Words,
        Field(
            description=(
                "h2h, spreads, totals, alternate_spreads, alternate_totals, or a player prop's key."
            )
        ),
    ]
    pick: Annotated[Words, Field(description="The side: a team, over or under.")]
    player: Annotated[Words | None, Field(description="For a player prop, the player.")] = None
    point: Annotated[Figure | None, Field(description="The line, such as -6.5 or 44.5.")] = None
    sport: Annotated[
        Words | None,
        Field(
            description=(
                "The odds provider's name for the leg's sport, when it is not the parlay's."
            )
        ),
    ] = None
    legs: Annotated[
        int | None,
        Field(ge=2, description="How many legs the parlay has, if it was logged without it."),
    ] = None

    def new_leg(self) -> NewLeg:
        """The leg as `bets leg` takes it."""
        return NewLeg(**self.model_dump())


# The form under a matched prop that names its player, as `bets player` does. What it says
# next is said under the bet, as with Match to its game.
PLAYER_FORM = LINK_FORM


class PlayerIn(Schema):
    """The player a prop in the log is on, to name as `sportstools bets player` would."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    player: Annotated[Words, Field(description="The player's full name.")]


# Correct bet, the form under every bet, which corrects its details as `bets edit` does
# (web/src/CorrectBet.tsx). Its boxes have the names of the Add a bet form's. What it says
# next is said under the bet, where the forms that match it are.
EDIT_FORM = replace(
    LINK_FORM,
    match_bet="It will not get a closing price until it is matched to its game. Match it below.",
    match_legs=(
        "It can get a closing price once each leg is matched to its game. Match them one at "
        f"a time below. {TWO_ON_ONE_GAME}"
    ),
    anyway=replace(
        LINK_FORM.anyway,
        match_bet="Match it to its game all the same below, so {counted} it there.",
        match_legs=(
            "Match each leg to its game all the same, one at a time below, so {counted} all its "
            "games."
        ),
    ),
)


class EditIn(Schema):
    """Details of a bet in the log to correct, as `sportstools bets edit` would, from the
    page that showed it.

    Each field but `version` is the option of the same name, and only those given change.
    One given as null is taken out, as `--clear` does, which a bet refuses for what it
    needs, such as its odds. A boost taken out takes its cap with it, unless a cap is given.
    A refusal names the Correct bet form's boxes, as `EDIT_FORM` does.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Annotated[
        str,
        Field(
            description=(
                "The bet's version, as the page showed it. A bet changed since is not corrected."
            )
        ),
    ]
    # Only a settled bet needs it, as `--reason` is needed, so it is not required here: one
    # left out is blank, which the engine refuses for a settled bet in words that name no
    # option.
    reason: Annotated[
        str,
        Field(
            description=(
                "Why it is corrected, such as typed it wrong, which a settled bet needs. It is "
                "kept with the bet's earlier row."
            )
        ),
    ] = ""
    book: Annotated[LogBook | None, Field(description="The book it was placed at.")] = None
    pick: Annotated[Words | None, Field(description="The side: a team, over or under.")] = None
    player: Annotated[Words | None, Field(description="For a player prop, the player.")] = None
    point: Annotated[Figure | None, Field(description="The line, such as -6.5 or 44.5.")] = None
    odds: Annotated[
        Figure | None, Field(description="American odds as listed, before any boost.")
    ] = None
    boost: Annotated[Figure | None, Field(description="A profit boost, in percent.")] = None
    boost_cap: Annotated[
        Figure | None, Field(description="The most the boost adds to a win, in dollars.")
    ] = None
    stake: Annotated[Figure | None, Field(description="The stake in dollars.")] = None
    bonus_bet: Annotated[bool, Field(description="Whether the stake was a bonus bet.")] = False
    placed: Annotated[Words | None, Field(description="When it was placed, in Eastern time.")] = (
        None
    )
    note: Annotated[str | None, Field(description="Anything to remember about the bet.")] = None

    def values(self) -> dict[str, object]:
        """The details given, by the bet's own names, as `bets edit` takes them."""
        given = self.model_dump(exclude_unset=True, exclude={"version", "reason"})
        if "note" in given:
            given["note"] = given["note"] or ""
        if "boost" in given and given["boost"] is None:
            given.setdefault("boost_cap", None)
        return {_BET_NAMES.get(name, name): value for name, value in given.items()}


# The bet's own names for the details that a request names as the options do.
_BET_NAMES = {"pick": "selection", "note": "notes"}


class CloseIn(Schema):
    """A read of the closing prices due, as `sportstools bets close` would make it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    props: Annotated[
        bool,
        Field(
            description=(
                "Whether to read the player props and alternate lines too, a game at a time."
            )
        ),
    ] = False


class RemoveIn(Schema):
    """A bet to remove from the log, as `sportstools bets remove` would, from the page that
    showed it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Annotated[
        str,
        Field(
            description=(
                "The bet's version, as the page showed it. A bet changed since is not removed."
            )
        ),
    ]
    # Required, as `--reason` is: a body without one is refused like any value missing, and
    # a blank one in the engine's words, as the command line refuses it.
    reason: Annotated[
        str,
        Field(
            description=(
                "Why it is removed, such as logged twice, which must be given. It is kept with it."
            )
        ),
    ]


class BetChangedOut(Schema):
    """A bet added, matched, given its player, settled, settled again, corrected or removed
    from the page, or the closing prices read there, in the words the command line prints."""

    lines: list[ItemOut]


class BankrollPage(Schema):
    notice: str | None
    sections: list[ItemOut]
    notes: list[str]


class SummaryPage(Schema):
    year: int
    # The years the log holds settled bets for, and this one, earliest first.
    years: list[int]
    title: list[str]
    sections: list[ItemOut]
    remarks: list[str]
    notes: list[str]


class SectionOut(Schema):
    title: str
    items: list[ItemOut]


class ExposurePage(Schema):
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    heading: str
    remarks: list[str]
    sections: list[SectionOut]
    notes: list[str]


class BacktestPage(Schema):
    # The last run kept, if there is one.
    run: BacktestRun | None
    # Whether the service is running one now.
    running: bool
    how: list[str]


def _out(item: Item) -> ItemOut:
    return ItemOut(text=item.text, items=[_out(under) for under in item.items])


def outline(lines: Iterable[str]) -> list[ItemOut]:
    """The lines of a report as an outline, each under the line it is indented beneath."""
    return [_out(item) for item in nest(lines)]


def sections(texts: Iterable[str]) -> list[ItemOut]:
    """Each section of a report, which starts at the margin, as one item."""
    return [item for text in texts for item in outline(text.splitlines())]


def cards(texts: Iterable[str]) -> list[ItemOut]:
    """Each section of a report as exactly one item, for a page that names an item by its
    section's place, as the promotions page does to take a promotion out.

    A section's lines are indented under its first, so this is `sections` as long as they
    are. A line that is not is kept in its section's item, where `sections` would make it an
    item of its own and put every item after it one place out.
    """
    found = []
    for text in texts:
        first, *more = outline(text.splitlines()) or [ItemOut(text="", items=[])]
        found.append(ItemOut(text=first.text, items=[*first.items, *more]))
    return found


class TeamReviewOut(Schema):
    league: LeagueOut
    # Why there is nothing to review in this league. None when there is a review.
    skipped: str | None
    # The season in a few sentences, with where the tool's difference comes from under the
    # line that leads into it, as `review` prints them.
    summary: list[ItemOut]
    # Each week's figures, then what the tool and the best lineup would have changed.
    table: TableOut
    weeks: list[ItemOut]


class LeagueChoice(Schema):
    """A league of the user's that can be chosen for the review, by its name."""

    league_id: str
    name: str


class ReviewPage(Schema):
    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The user's leagues in the season, in Sleeper's order, and the one reviewed.
    leagues: list[LeagueChoice]
    league: str
    # The season's finished weeks, any of which can be reviewed alone.
    finished: list[int]
    # The week reviewed alone, or None for every finished week.
    week: int | None
    # Which weeks are reviewed, empty when none is, and the projections behind the tool.
    title: str
    source: str
    teams: list[TeamReviewOut]
    # Why nothing is reviewed, when no week is finished or the week asked for is not.
    message: str | None
    notes: list[str]


def team_review_out(team: TeamReview) -> TeamReviewOut:
    weeks = team.weeks
    rows = [list(review_report.table_row(week)) for week in weeks]
    return TeamReviewOut(
        league=league_out(team.entry),
        skipped=team.skipped,
        summary=outline(review_report.summary_lines(weeks)) if weeks else [],
        table=TableOut(header=list(review_report.TABLE_HEADER), rows=rows),
        weeks=outline(line for week in weeks for line in review_report.week_lines(week)),
    )


def review_page(  # noqa: PLR0913 - each is a part of the page the engine found, by name
    report: SeasonReview,
    *,
    seasons: list[int],
    leagues: Sequence[League],
    league: str,
    finished: list[int],
    week: int | None,
    message: str | None,
) -> ReviewPage:
    """The review of one league's lineups in a season, with the seasons, the leagues and the
    weeks to choose from."""
    return ReviewPage(
        season=report.season,
        seasons=seasons,
        leagues=[LeagueChoice(league_id=found.league_id, name=found.name) for found in leagues],
        league=league,
        finished=finished,
        week=week,
        title=review_report.title(report) if report.weeks else "",
        source=review_report.source_line(report),
        teams=[team_review_out(team) for team in report.teams],
        message=message,
        notes=review_report.notes(WEB_APP),
    )


class RosterTableOut(Schema):
    # What the table holds, when the section has more than one: "You got", "You gave up".
    title: str | None
    header: list[str]
    rows: list[list[str]]
    # What a mark in the table means, when a row has one.
    note: str | None = None


class RosterSectionOut(Schema):
    """One draft, trade or waiver move, or a league's claims, as the command prints it."""

    heading: str
    # What it came to, in sentences, before its tables.
    lines: list[str]
    tables: list[RosterTableOut]
    # What else it brought, after its tables.
    after: list[str]


class RosterTeamOut(Schema):
    league: LeagueOut
    # Why there is nothing to review in this league. None when there is a review.
    skipped: str | None
    # The league's trades or moves in a few sentences. Each draft has its own.
    summary: list[str]
    sections: list[RosterSectionOut]
    # That a keeper or dynasty league's players can be worth more than this season.
    closing: list[str]


class RosterReviewPage(Schema):
    """The review of a season's draft, trades or waiver moves."""

    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The review's title and the weeks it grades on, empty when no week is finished.
    title: str
    graded: str
    teams: list[RosterTeamOut]
    # Why nothing is reviewed, when no week of the season is finished.
    message: str | None
    notes: list[str]


def _roster_team(team: TeamLayout) -> RosterTeamOut:
    return RosterTeamOut(
        league=league_out(team.entry),
        skipped=team.skipped,
        summary=team.summary,
        sections=[RosterSectionOut.model_validate(asdict(section)) for section in team.sections],
        closing=team.closing,
    )


def roster_page(
    layout: Layout | None,
    *,
    season: int,
    seasons: list[int],
    message: str | None,
    notes: list[str],
) -> RosterReviewPage:
    """The review of a season's draft, trades or waiver moves, or why there is none.

    `notes` are the review's own, which the page shows when no week is finished either.
    """
    return RosterReviewPage(
        season=season,
        seasons=seasons,
        title=layout.title if layout else "",
        graded=layout.graded if layout else "",
        teams=[_roster_team(team) for team in layout.teams] if layout else [],
        message=message,
        notes=layout.notes if layout else notes,
    )


@dataclass(frozen=True)
class PriceState:
    """What the engine knows of a page's prices."""

    # When the oldest of the prices shown was read. None when the page shows none.
    read_at: datetime | None
    # What a read now would cost, in credits.
    cost: int
    key_set: bool
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # False when there is nothing to read prices for, and what the page then says.
    needed: bool = True
    nothing: str = NOTHING_TO_READ
    # What each game a promotion reads player props or alternate lines in adds to
    # `cost`, when the list of games is not kept and they cannot be counted. 0 when `cost`
    # is the whole of it.
    per_game: int = 0


def prices_out(state: PriceState, now: datetime) -> PricesOut:
    """Where the prices stand, in sentences, and whether the button can read them."""
    if not state.needed:
        return PricesOut(read=False, lines=[state.nothing], can_read=False, credits=0)
    zone = now.tzinfo
    lines = []
    if state.read_at is None:
        lines.append(NOT_READ)
    else:
        lines.append(
            f"Prices read {age(now - state.read_at)} ago, at {when(state.read_at, zone)}. "
            "Each price below says how long ago it was seen at its book."
        )
    if not state.key_set:
        lines.append(NO_KEY)
    elif state.per_game:
        each = f"up to {credits(state.per_game)}"
        cost = (
            f"{credits(state.cost)} of The Odds API, and {each} more"
            if state.cost
            else f"{each} of The Odds API"
        )
        lines.append(
            f"A new read costs {cost} for each game whose player props or alternate lines are "
            "read. The games are counted once their list is read, which is free and comes with "
            "the first read."
        )
    elif state.cost:
        lines.append(f"A new read costs {credits(state.cost)} of The Odds API.")
    else:
        lines.append(REUSED)
    # With prices on the page, its own notes say what credits are left.
    if state.read_at is None and state.usage is not None:
        lines.append(usage_note(state.usage, zone))
    return PricesOut(
        read=state.read_at is not None,
        lines=lines,
        can_read=state.key_set,
        credits=state.cost,
        per_game=state.per_game,
    )


def credits(count: int) -> str:
    return "1 credit" if count == 1 else f"{count} credits"


def promos_page(report: PromoReport, state: PriceState, log: LoggedBets) -> PromosPage:
    """The promotions with the best use of each, from prices already read. A bet recommended
    that is in the owner's `log` already is said to be, and so is a log that could not be
    read."""
    shown = cards(promos_report.sections(report))
    same_game = same_game_out(report, log.known)
    recommended = plays_out(report, shown, log.known)
    unread = None
    if log.error is not None and (recommended or same_game):
        unread = log_unread(NO_BET_LOOKED_FOR, log.error)
    return PromosPage(
        heading=promos_report.title(report),
        promotions=shown,
        entered=[recommendation.promotion.name for recommendation in report.recommendations],
        remarks=promos_report.remarks(report),
        notes=promos_report.footnotes(report),
        prices=prices_out(state, report.generated),
        same_game=same_game,
        plays=recommended,
        not_logged=[
            NotLoggedOut(
                section=section,
                line=_line(shown[section], promos_report.PLAY_HEADINGS),
                text=why,
            )
            for section, recommendation in enumerate(report.recommendations)
            if (why := not_logged(recommendation)) is not None
        ],
        log_unread=unread,
    )


def plays_out(report: PromoReport, shown: Sequence[ItemOut], log: Sequence[Bet]) -> list[PlayOut]:
    """Every bet recommended that can be logged, with the promotion it is for and the line of
    its card, among those `shown`, that it goes under."""
    return [
        PlayOut(
            section=section,
            line=_line(
                shown[section],
                promos_report.PLAY_HEADINGS
                if play.kind == "play"
                else promos_report.HEDGE_HEADINGS,
            ),
            promotion=recommendation.promotion.name,
            kind=play.kind,
            bet=play.name,
            version=play.version,
            odds=f"{play.odds:+d}",
            stake=f"{play.stake:.2f}",
            says=play.says(),
            logged=_in_the_log(play.logged_as(), report.generated, log, play.namesakes),
        )
        for section, recommendation in enumerate(report.recommendations)
        for play in plays(recommendation)
    ]


def _line(card: ItemOut, headings: Collection[str]) -> int:
    """Which of the lines right under a card's first is one of `headings`."""
    return [item.text in headings for item in card.items].index(True)


def _in_the_log(
    values: Mapping[str, object], now: datetime, log: Sequence[Bet], namesakes: Namesakes
) -> str | None:
    """That the bet these values make is in the log already, by its number. None when it is
    not."""
    bet = logged_already(log, {"placed": now, **values}, namesakes)
    return None if bet is None else _logged_as(bet.id)


def _logged_as(number: int) -> str:
    return f"This bet is in your log, as bet #{number}."


def same_game_out(report: PromoReport, log: Sequence[Bet]) -> list[SameGameOut]:
    """Every same-game parlay listed, with the promotion it is listed under, and whether it
    is in the owner's `log` already."""
    found = []
    for section, recommendation in enumerate(report.recommendations):
        for number, parlay in enumerate(recommendation.same_game, start=1):
            # Any price will do: the log knows a bet at whatever odds it was placed.
            alone = replace(report, recommendations=[recommendation])
            boost, checked = check_same_game(alone, number, parlay.likely_price)
            values = promos_report.log_values(checked, boost)
            namesakes = same_game_play(boost, checked).namesakes
            found.append(
                SameGameOut(
                    section=section,
                    promotion=recommendation.promotion.name,
                    number=number,
                    pair=pair_name(parlay),
                    games=parlay.event_ids,
                    version=check_version(boost, parlay),
                    logged=_in_the_log(values, report.generated, log, namesakes),
                )
            )
    return found


def same_game_check(
    checked: SameGameCheck,
    promotion: ParlayBoost,
    now: datetime,
    log: LoggedBets,
    standing: Standing | None = None,
) -> SameGameCheckOut:
    """A price checked for a same-game parlay, in the words the command line prints. One in
    the owner's `log` already is said to be, in place of how to log it. When the log could not
    be read, that is said after them."""
    values = promos_report.log_values(checked, promotion)
    logged = _in_the_log(values, now, log.known, same_game_play(promotion, checked).namesakes)
    unread = [] if log.error is None else [log_unread(MAY_BE_LOGGED, log.error)]
    return SameGameCheckOut(
        lines=outline([*promos_report.check_lines(checked, promotion, now, standing), *unread]),
        worth_taking=checked.worth_taking,
        version=check_version(promotion, checked.parlay),
        log=_log_out(checked, promotion) if checked.worth_taking and logged is None else None,
        logged=logged,
    )


def _log_out(checked: SameGameCheck, promotion: ParlayBoost) -> LogOut:
    return LogOut(
        text=promos_report.how_to_log(checked.parlay),
        command=promos_report.log_command(checked, promotion),
        odds=american(checked.price),
        stake=f"{checked.stake:.2f}",
        says=same_game_play(promotion, checked).says(),
    )


def play_logged(text: str, doubt: str | None) -> BetChangedOut:
    """What logging a bet the page recommends says, as `bets add` prints it, then what to
    check when the promotion does not take the odds or the stake it was placed at."""
    return BetChangedOut(lines=outline([*text.splitlines(), doubt or ""]))


def settled_out(bet: Bet) -> SettledOut | None:
    """How a bet ended, for the form that changes its result to start from, or None while it
    is open."""
    if bet.result == "open":
        return None
    return SettledOut(result=bet.result, payout=bet.payout)


def details_out(bet: Bet, now: datetime) -> BetDetailsOut:
    """A bet's details, for the form that corrects them to start from: each as the log
    writes it."""
    row = cells(bet)
    placed = bet.placed.astimezone(PENNSYLVANIA)
    return BetDetailsOut(
        book=bet.book,
        pick=row["selection"],
        player=row["player"],
        point=row["point"],
        odds=row["odds"],
        stake=row["stake"],
        boost=row["boost"],
        boost_cap=row["boost_cap"],
        bonus_bet=bet.bonus_bet,
        placed_day=f"{placed:%Y-%m-%d}",
        placed_time=f"{placed:%H:%M}",
        note=row["notes"],
        takes_player=bet.market not in TEAM_MARKETS and not bet.is_parlay,
        takes_line=bet.market != MONEYLINE and not bet.is_parlay,
        closing=close_at_stake(bet, now),
    )


def bet_changed(text: str) -> BetChangedOut:
    """What adding, matching, settling, correcting or removing a bet says, as the command
    line prints it."""
    return BetChangedOut(lines=outline(text.splitlines()))


def promo_changed(text: str) -> PromoChangedOut:
    """What adding a promotion or taking one out says, as the engine words it."""
    return PromoChangedOut(lines=outline(text.splitlines()))


def promos_unread(
    active: Sequence[AnyPromotion],
    expired: Sequence[AnyPromotion],
    now: datetime,
    state: PriceState,
    removed: Sequence[AnyPromotion] = (),
) -> PromosPage:
    """The active promotions as they were entered, while there are no prices to rate them."""
    return PromosPage(
        heading=promos_report.title(PromoReport(now, [])),
        promotions=cards(promos_report.listing(active, now)),
        entered=[promotion.name for promotion in active],
        remarks=promos_report.expiry_remarks(removed, expired),
        notes=[],
        prices=prices_out(state, now),
        same_game=[],
        plays=[],
        not_logged=[],
        log_unread=None,
    )


def promos_missing(notice: str, now: datetime) -> PromosPage:
    """The page while there is no promotions file: what to do, and nothing to read."""
    state = PriceState(read_at=None, cost=0, key_set=False, needed=False)
    return PromosPage(
        heading=promos_report.title(PromoReport(now, [])),
        promotions=[],
        entered=[],
        remarks=[notice],
        notes=[],
        prices=prices_out(state, now),
        same_game=[],
        plays=[],
        not_logged=[],
        log_unread=None,
    )


def smart_bets_page(
    report: SmartBetReport, state: PriceState, sports: Sequence[str], log: Sequence[Bet] = ()
) -> SmartBetsPage:
    """The bets that beat the fair price in one sport, from prices already read, with the
    `sports` to choose from and the owner's `log`."""
    return SmartBetsPage(
        heading=smart_bets_report.title(report),
        sport=report.sport,
        sports=sports_out(sports),
        summary=smart_bets_report.summary(report),
        bets=sections(smart_bets_report.sections(report)),
        to_log=[smart_bet_out(bet, report.generated, log) for bet in report.bets],
        notes=smart_bets_report.footnotes(report),
        prices=prices_out(state, report.generated),
    )


def _how_placed(bet: Bet) -> str:
    """What sets a bet in the log apart from one without a promotion on the same side."""
    if bet.notes:
        return f'with the note "{bet.notes}"'
    return "as a bonus bet" if bet.bonus_bet else "with a profit boost"


def smart_bet_out(
    bet: SmartBet, now: datetime, log: Sequence[Bet], *, no_stake: str = NO_STAKE
) -> ToLogOut:
    """A smart bet, with what the form that logs it starts from. It is named with its game and
    when that starts, since two games can have the same total, or the same teams. `no_stake` is
    said when there is no stake to start from."""
    play = smart_play(bet)
    says = play.says() if play.stake else [*play.says(), no_stake]
    other = None
    if bet.logged is None:
        other = on_same_side(log, smart_bet_values(bet, now), play.namesakes)
    if other is not None:
        says.append(SAME_SIDE.format(id=other.id, how=_how_placed(other)))
    return ToLogOut(
        bet=f"{play.name} ({game(bet.leg, now.tzinfo)})",
        version=play.version,
        odds=f"{play.odds:+d}",
        stake=f"{play.stake:.2f}" if play.stake else "",
        says=says,
        logged=None if bet.logged is None else _logged_as(bet.logged),
    )


def sports_out(sports: Sequence[str]) -> list[SportOut]:
    """The sports to choose from, each named as it starts a line: NFL, College football."""
    names = [smart_bets_report.sport_name(sport).removeprefix("the ") for sport in sports]
    return [
        SportOut(key=sport, name=name[:1].upper() + name[1:])
        for sport, name in zip(sports, names, strict=True)
    ]


def smart_bets_unread(
    now: datetime, state: PriceState, sport: str, sports: Sequence[str], markets: Collection[str]
) -> SmartBetsPage:
    """The page of a sport before any of its prices are read, with what its edges will leave
    out when one of the `markets` it reads has lines that can push. The helpline is shown all
    the same."""
    can_push = not {SPREADS, TOTALS}.isdisjoint(markets)
    unmeasured = smart_bets_report.pushes_unmeasured(sport) if can_push else None
    return SmartBetsPage(
        heading=smart_bets_report.title(SmartBetReport(now, [], 0, sport=sport)),
        sport=sport,
        sports=sports_out(sports),
        summary=[] if unmeasured is None else [unmeasured],
        bets=[],
        to_log=[],
        notes=[smart_bets_report.HELPLINE],
        prices=prices_out(state, now),
    )


def closing_out(  # noqa: PLR0913 - each figure is the engine's, named
    found: Due,
    now: datetime,
    *,
    credits: int,
    prop_credits: int,
    key_set: bool,
    usage: Usage | None,
) -> ClosingOut | None:
    """Where the open bets' closing prices stand: what is due now, as `bets close` would
    read it, or which game kicks off next. None when no open bet can be given one.

    `credits` is what reading the moneylines, spreads and totals due costs now, and
    `prop_credits` the most reading the props as well adds, with the prices kept from the
    last ten minutes reused. A read is said to cost nothing only when neither costs a
    credit: with the props still to pay for, only the rest is.
    """
    due_now = [*found.featured, *found.props]
    if due_now:
        lines = [f"Kicking off in the next {found.minutes} minutes: {names(due_now)}."]
        if found.props:
            lines.append(
                f"Of those, {_by_game_kinds(found.props)}, read one game at a time at up to a "
                "credit for each market read on the game."
            )
    elif (upcoming := next_up(found, now)) is not None:
        lines = [
            "No open bet that can get a closing price kicks off in the next "
            f"{found.minutes} minutes. {upcoming}"
        ]
    else:
        return None
    if not key_set:
        lines.append(NO_KEY)
    elif due_now and not credits and not prop_credits:
        lines.append(REUSED)
    elif found.featured and not credits:
        lines.append(MAIN_REUSED)
    if usage is not None:
        lines.append(usage_note(usage, now.tzinfo))
    return ClosingOut(
        lines=lines,
        can_read=key_set and bool(due_now),
        main=bool(found.featured),
        credits=credits,
        props=bool(found.props),
        prop_credits=prop_credits,
    )


def _by_game_kinds(props: Sequence[Target]) -> str:
    """Which of the bets and legs read one game at a time are player props and which are
    alternate lines, as in "bet #3 is a player prop and bet #4 is an alternate line"."""
    alternates = [target for target in props if alternate_line(target.pick.market)]
    players = [target for target in props if not alternate_line(target.pick.market)]
    said = []
    if players:
        kind = "is a player prop" if len(players) == 1 else "are player props"
        said.append(f"{names(players)} {kind}")
    if alternates:
        kind = "is an alternate line" if len(alternates) == 1 else "are alternate lines"
        said.append(f"{names(alternates)} {kind}")
    return " and ".join(said)


def bets_page(
    bets: Sequence[Bet],
    now: datetime,
    closing: ClosingOut | None = None,
    notice: str | None = None,
) -> BetsPage:
    """The bet log: how it has done, where its closing prices stand, then every bet, newest
    first. Each step still to take is named by the page's own buttons and forms."""
    if notice is not None:
        return BetsPage(
            heading="Bet log",
            notice=notice,
            sections=[],
            open=None,
            closing=None,
            bets=[],
            notes=list(bets_report.REPORT_NOTES),
        )
    return BetsPage(
        heading=bets_report.report_title(bets, now),
        notice=None,
        sections=sections(bets_report.report_sections(bets, now, steps=BETS_PAGE)),
        open=bets_report.open_line(bets),
        closing=closing,
        bets=[
            BetItemOut(
                id=bet.id,
                version=version(bet),
                open=bet.is_open,
                settled=settled_out(bet),
                item=outline(bets_report.bet_lines(bet, now, steps=BETS_PAGE))[0],
                details=details_out(bet, now),
                match=match_out(to_match(bet, now)),
                name_player=player_to_name(bet, now),
            )
            for bet in bets_report.newest_first(bets)
        ],
        notes=list(bets_report.REPORT_NOTES),
    )


def bankroll_page(standing: Standing | None, now: datetime, notice: str | None) -> BankrollPage:
    """The bankroll rules and where the bankroll stands, or why there is nothing to show."""
    if standing is None:
        return BankrollPage(notice=notice, sections=[], notes=[bets_report.BANKROLL_NOTE])
    return BankrollPage(
        notice=None,
        sections=sections(bets_report.bankroll_sections(standing, now)),
        notes=[bets_report.BANKROLL_NOTE],
    )


def summary_page(summary: YearSummary, years: Sequence[int], now: datetime) -> SummaryPage:
    """A year's settled bets added up, for tax records."""
    return SummaryPage(
        year=summary.year,
        years=list(years),
        title=bets_summary.summary_title(summary, now),
        sections=sections(bets_summary.summary_sections(summary)),
        remarks=bets_summary.summary_remarks(summary, steps=BETS_PAGE),
        notes=list(bets_summary.NOTES),
    )


def backtest_page(run: BacktestRun | None, running: bool) -> BacktestPage:
    return BacktestPage(run=run, running=running, how=list(BACKTEST_HOW))


def exposure_page(report: Exposure, weeks: Weeks) -> ExposurePage:
    """What rides on each game, as `exposure` prints it."""
    return ExposurePage(
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        heading=exposure_report.heading(report),
        remarks=exposure_report.remarks(report),
        sections=[
            SectionOut(title=title, items=outline(lines))
            for title, lines in exposure_report.sections(report, steps=OTHER_PAGES)
        ],
        notes=exposure_report.notes(report, exposure_report.PAGE),
    )
