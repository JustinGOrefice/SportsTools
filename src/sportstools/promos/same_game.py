"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that outcomes from one game all win, and from that the
shortest price the book could offer that is still worth taking with the boost. The owner
looks the parlays up in the book's app, and `check` says whether the price the app offers
clears that mark.

Two legs are a game's side (its moneyline or its spread) with its total, or a team's
moneyline with a half-point spread. Three are its moneyline, a half-point spread and its
total. Two legs may also be, for a parlay boost that names prop markets, a player prop
with its game's total or a side, linked as `PROP_LINKS` measured, or two props of one
game, linked as `PROP_PAIR_LINKS` measured. Three to five may be props with a side, or a
moneyline and a spread, and a total at most, every pair of them linked as measured and all
of them at once as `copula.below_all` puts them together. The NFL, the NBA, college
basketball and college football are covered, where a game's sides and total were checked
against what happened, and props in the NFL alone. ROADMAP.md, Phase 5, has the
measurements.

Every leg is won on one of two numbers from the game: the margin between the teams, for
a moneyline or a spread, or the points scored, for a total. Legs on the margin are
decided by one number, so a team's moneyline with its own spread wins as the spread does,
and a favourite's moneyline with the underdog's spread wins only when the favourite wins
by less than the points, which is listed only in the sports of `NARROW_WINS`, at the share
of its chance that it came in at there. The margin and the points are linked as
`SIDE_TOTAL_LINKS` has it for the sport and the spread, and where a band leans one way,
only the legs its lean makes likelier are listed. `copula.rectangle` puts the two together.
"""

import hashlib
import math
import statistics
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations, product

from sportstools.odds.consensus import family
from sportstools.odds.models import FEATURED_MARKETS, MONEYLINE, SPREADS, TOTALS, Event
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NFL
from sportstools.promos import copula, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.players import Players, told_apart


@dataclass(frozen=True)
class Band:
    """A band of the points a favourite gives, more than the band before it gives and up
    to `top`, and how its game's margin goes with the points there."""

    top: float
    # The correlation of the favourite's margin with the points once each is put on the
    # normal scale (a Gaussian copula), fitted on the favourite covering with the over.
    link: float
    # Whether a moneyline goes with the total at `link`. Where it does not, a moneyline
    # goes with the total only beside its own team's spread, which it does not narrow.
    moneyline: bool = True
    # Which way the favourite's margin goes with the points: 1 for the favourite's side
    # with the over, -1 for it with the under, 0 for neither. A link leans its own way, so
    # 0 here takes the sign of `link`; a band whose link is 0 may lean where the data did
    # on every season though no link held up. Where it leans, only the legs it makes
    # likelier together are listed (`_link_holds`), at the chance `link` gives, so a
    # parlay there may be counted a little less likely than it is but never likelier.
    lean: int = 0
    # The link for legs won where a team wins, not where a spread is covered, where the
    # favourite winning with the over held up at a figure of its own. Left out, it is `link`.
    winning: float | None = None

    def __post_init__(self) -> None:
        sign = (self.link > 0.0) - (self.link < 0.0)
        if self.lean not in (-1, 0, 1) or (sign and self.lean not in (0, sign)):
            raise ValueError("a band leans 1 or -1, the way its link does, or 0")
        if self.winning is not None and self.winning * (sign or self.lean) <= 0.0:
            raise ValueError("a band's link for winning goes the way the band leans")
        if sign:
            # Frozen, so set as the dataclass sets it.
            object.__setattr__(self, "lean", sign)


# How a game's margin, from the favourite's side, and its total points go together, by
# sport, in bands of the points the favourite gives, from the fewest. Each band takes in
# its top, as the measuring did: a favourite giving 10 points is in the band up to 10. A
# link within two standard errors of 0 when fitted on earlier seasons, or that later
# seasons agreed with less than with 0, is 0. ROADMAP.md, Phase 5, has the figures.
#
# The NFL, on nflverse's schedules. For a side with the total, 1999 to 2025: the
# correlation of the two counted as won or lost is 0.004 ± 0.012 for the favourite
# covering with the over, across 6,947 games, and 0.006 ± 0.012 for the favourite winning
# with the over, across 7,125, which neither band of spreads nor third of those seasons
# moves from 0. For the moneyline, the spread and the total together, 2006 to 2025, fitted
# on 2006 to 2015 and checked on 2016 to 2025. Both count the two as unlinked, so the legs
# on the margin and the legs on the points multiply. `scripts/same_game_link.py` and
# `scripts/same_game_three_legs.py` measure it again.
#
# College basketball and college football, on the betting lines CollegeBasketballData and
# CollegeFootballData keep, which are of unknown timing: neither site says they are the
# closing lines. `scripts/college_same_game.py` fitted the link in bands of the spread set
# beforehand, 5 points wide in basketball and 7 in football, on earlier seasons, and
# checked it on later ones, on the favourite covering with the over and again on the
# favourite winning with the over.
#
# Where no link held but the data leaned one way on every season and on every provider
# read, the band leans that way with a link of 0 (`Band.lean`), as the owner decided on
# 2026-12-22: only the legs the lean makes likelier are listed, counted as unlinked.
#
# In college basketball, on teamrankings' lines for 2013 to 2023 (45,439 games), no band
# held on the favourite covering, so it is 0. A favourite giving more than 5 points and up
# to 15 leans a little the other way: -0.031 ± 0.013 from 5 to 10 and -0.059 ± 0.019 from
# 10 to 15 on every season, and -0.020 to -0.075 on every provider. One giving more than 20
# leans with the over: +0.109 ± 0.034 on every season, and +0.10 to +0.18 on every
# provider. Winning with the over held for 10 to 15 points, at -0.070 ± 0.025 across 6,740
# games, and it is counted for legs won where a team wins (`Band.winning`). Every provider
# read put it between -0.050 and -0.076, and on each the underdog won with the over within
# half a standard error of as often as -0.070 says.
#
# In college football, on Bovada's lines for 2019 to 2025 between two FBS teams (4,539
# games), only a favourite giving more than 21 points held: fitted on 2019 to 2022 at
# +0.237 ± 0.086 (309 games), it raised the log-likelihood of 2023 to 2025 (284 games) by
# 8.3 against 0. Fitted again on every season, it is +0.320 ± 0.060, across 593 games:
# such a favourite covering goes with the over. Winning did not, and an upset did not go
# with the total as the link says, so a moneyline goes with it only beside its own spread,
# which it does not narrow: the favourite's.
# A game with a team from outside FBS, which the tool cannot tell apart, was linked more
# strongly, +0.582 ± 0.075 across 248 games, so only the legs the link makes likelier are
# listed there (`_link_holds`). One giving more than 14 points and up to 21 leans with the
# over too: +0.166 ± 0.060 on every season, and +0.16 to +0.30 on every provider.
#
# The NBA, for which no source allowed so far has past spreads and totals. On 2026-12-23
# the owner said yes to measuring it on the free data already allowed, a weaker method than
# closing lines. How was Claude's choice in building it: each game's spread was worked out
# from Bet Better's closing win chance, and its total from the two teams' other games that
# season. `scripts/nba_same_game.py` runs it, and runs it on the other three sports too,
# whose lines are known: there it came within 0.04 of the link on the lines in every band
# of more than 1,000 games. Fitted on 2021-22 to 2023-24 and checked on 2024-25 to March
# 2026, no band of the spread held, whether the favourite covered or won. On every game,
# 5,896 of them, winning with the over is +0.047 ± 0.022 and above 0 in every band, and the
# later seasons agreed, but the earlier fit was within two errors of 0, so it leans.
# Covering with the over went the same way, +0.022 ± 0.020, which alone is too little to
# lean, but a spread listed with either total could be counted a little too likely. The
# owner chose on 2026-12-23 to list a spread only the way it went too. So the NBA has one
# band, unlinked, which leans to the over.
SIDE_TOTAL_LINKS: Mapping[str, tuple[Band, ...]] = {
    NFL: (Band(math.inf, 0.0),),
    NCAAB: (
        Band(5.0, 0.0),
        Band(10.0, 0.0, lean=-1),
        Band(15.0, 0.0, lean=-1, winning=-0.070),
        Band(20.0, 0.0),
        Band(math.inf, 0.0, lean=1),
    ),
    NCAAF: (
        Band(14.0, 0.0),
        Band(21.0, 0.0, lean=1),
        Band(math.inf, 0.320, moneyline=False),
    ),
    NBA: (Band(math.inf, 0.0, lean=1),),
}

# The sports the parlays were checked in. A promotion for any other gets none.
MEASURED_SPORTS = frozenset(SIDE_TOTAL_LINKS)
# The sports player props are paired in: only the NFL's were measured with their games.
PROP_SPORTS = frozenset({NFL})


@dataclass(frozen=True)
class NarrowWin:
    """How often the favourite won by less than the points it gives, up to `top` of them and
    more than the one before it, as a share of the chance the two legs' own chances give."""

    top: float
    share: float = 1.0


# The sports where the favourite's moneyline with the underdog's spread is listed, and what
# its chance is counted at. That chance is the two legs' added less 1, so a small error in
# either moves it most. In the NFL and college basketball it came in about as often on past
# games as that said. In college football, on Bovada's lines between two FBS teams, it did
# where the favourite gave more than 14 points: 192 times in 468 games, where the chances
# gave 191.6. Up to 14 it came in 190 times in 1,235 games, where they gave 227.9, a share
# of 0.83 ± 0.06, and it was short on DraftKings' and ESPN Bet's lines too, at 0.85 and
# 0.87. So up to 14 points it is counted at 0.83, the lowest of the three providers' own
# figures, and it is listed only where it is still the best parlay of its game. Those are
# on different seasons, from where each one's moneylines start: Bovada's on 2021 to 2025,
# DraftKings' on 2023 to 2025 and ESPN Bet's on 2024 and 2025. On 2024 and 2025 alone,
# Bovada's is 0.73 ± 0.09 and DraftKings' 0.78 ± 0.08, both below 0.83.
# `scripts/college_same_game.py` measures it. In the NBA it was not checked: that needs
# past spreads, and those worked out from the win chance would only give that chance back.
NARROW_WINS: Mapping[str, tuple[NarrowWin, ...]] = {
    NFL: (NarrowWin(math.inf),),
    NCAAB: (NarrowWin(math.inf),),
    NCAAF: (NarrowWin(14.0, 0.83), NarrowWin(math.inf)),
}

# How many parlays of each size to show, each from a different game, so that a game the
# book will not combine leaves others to try.
SHOWN = 3

SIDES = frozenset({MONEYLINE, SPREADS})

_NORMAL = statistics.NormalDist()

# The markets a same-game parlay of each size is built from, one leg from each: two legs
# of one market on one game either cannot both win or repeat each other. So three is the
# most these markets give.
BUILDS: dict[int, tuple[tuple[str, ...], ...]] = {
    2: ((MONEYLINE, TOTALS), (SPREADS, TOTALS), (MONEYLINE, SPREADS)),
    3: ((MONEYLINE, SPREADS, TOTALS),),
}

# How each player prop goes with its game, as the latent link `latent_joint` takes: with
# the over, and with the player's own team covering the spread or winning outright, each
# from the prop's over (or, for an anytime touchdown, its "Yes"). Measured on nflverse's
# player stats and schedules for 2006 to 2025 by `scripts/prop_link.py`, against the line
# a book would most likely set, the middle of the player's other games that season. Each
# link held on the seasons from 2018 on when fitted on the ones before. One within two
# standard errors of nothing, or that the held-out seasons agreed with less than with no
# link, is 0. ROADMAP.md, Phase 5, has the figures. That run took the Rams', Chargers' and
# Raiders' players for the visitors in their home games while nflverse's schedules used
# their old names; ROADMAP.md, Phase 7, says what that moves.
PROP_LINKS: Mapping[str, Mapping[str, float]] = {
    "player_pass_yds": {TOTALS: 0.336, SPREADS: 0.0, MONEYLINE: 0.0},
    "player_pass_attempts": {TOTALS: 0.093, SPREADS: -0.307, MONEYLINE: -0.324},
    "player_pass_completions": {TOTALS: 0.172, SPREADS: -0.127, MONEYLINE: -0.136},
    "player_pass_tds": {TOTALS: 0.468, SPREADS: 0.263, MONEYLINE: 0.214},
    "player_rush_yds": {TOTALS: 0.060, SPREADS: 0.323, MONEYLINE: 0.329},
    "player_rush_attempts": {TOTALS: 0.0, SPREADS: 0.406, MONEYLINE: 0.421},
    "player_reception_yds": {TOTALS: 0.154, SPREADS: 0.022, MONEYLINE: 0.027},
    "player_receptions": {TOTALS: 0.096, SPREADS: -0.060, MONEYLINE: -0.053},
    "player_anytime_td": {TOTALS: 0.253, SPREADS: 0.201, MONEYLINE: 0.222},
    "qb:player_rush_yds": {TOTALS: 0.066, SPREADS: 0.0, MONEYLINE: 0.0},
    "qb:player_rush_attempts": {TOTALS: 0.0, SPREADS: 0.186, MONEYLINE: 0.259},
    "qb:player_anytime_td": {TOTALS: 0.207, SPREADS: 0.144, MONEYLINE: 0.173},
}

# A quarterback's rushing props were measured apart from a running back's, since a book
# posts them for quarterbacks who run and their links are not a running back's. Their
# links are kept under `QUARTERBACK` and the market: see `link_key`.
QUARTERBACK = "qb:"
QB_RUSHING = frozenset({"player_rush_yds", "player_rush_attempts", "player_anytime_td"})

# The positions each prop's link was measured for, by its link key. A wide receiver's
# rushing yards, say, were not, so their rushing props are not paired.
_PASSER = frozenset({"QB"})
_CATCHERS = frozenset({"WR", "TE", "RB"})
PROP_POSITIONS: Mapping[str, frozenset[str]] = {
    "player_pass_yds": _PASSER,
    "player_pass_attempts": _PASSER,
    "player_pass_completions": _PASSER,
    "player_pass_tds": _PASSER,
    "player_rush_yds": frozenset({"RB"}),
    "player_rush_attempts": frozenset({"RB"}),
    "player_reception_yds": _CATCHERS,
    "player_receptions": _CATCHERS,
    "player_anytime_td": _CATCHERS,
    "qb:player_rush_yds": _PASSER,
    "qb:player_rush_attempts": _PASSER,
    "qb:player_anytime_td": _PASSER,
}

# How two players' props in one game stand: the same player's, teammates' or opponents'.
SAME_PLAYER = "same player"
TEAMMATES = "teammates"
OPPONENTS = "opponents"

# How two player props from one game go together, as the latent link `latent_joint` takes,
# from both overs, by the two link keys in order and how the players stand. Measured on
# nflverse's player stats and schedules for 2006 to 2025 by `scripts/prop_pair_link.py`,
# with each prop's line set as `PROP_LINKS`' are. Each held on the seasons from 2018 on
# when fitted on the ones before. One within two standard errors of nothing, or that the
# held-out seasons agreed with less than with no link, is 0. A pair that is not here, such
# as two lines of one player's market or a pair with too few games to measure, is not
# paired. ROADMAP.md, Phase 5, has the figures.
PROP_PAIR_LINKS: Mapping[tuple[str, str, str], float] = {
    ("player_anytime_td", "player_anytime_td", OPPONENTS): 0.000,
    ("player_anytime_td", "player_pass_attempts", OPPONENTS): 0.114,
    ("player_anytime_td", "player_pass_completions", OPPONENTS): 0.084,
    ("player_anytime_td", "player_pass_tds", OPPONENTS): 0.055,
    ("player_anytime_td", "player_pass_yds", OPPONENTS): 0.078,
    ("player_anytime_td", "player_reception_yds", OPPONENTS): 0.032,
    ("player_anytime_td", "player_receptions", OPPONENTS): 0.039,
    ("player_anytime_td", "player_rush_attempts", OPPONENTS): -0.092,
    ("player_anytime_td", "player_rush_yds", OPPONENTS): -0.067,
    ("player_anytime_td", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_anytime_td", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_anytime_td", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_attempts", "player_pass_attempts", OPPONENTS): -0.130,
    ("player_pass_attempts", "player_pass_completions", OPPONENTS): -0.112,
    ("player_pass_attempts", "player_pass_tds", OPPONENTS): 0.153,
    ("player_pass_attempts", "player_pass_yds", OPPONENTS): 0.000,
    ("player_pass_attempts", "player_reception_yds", OPPONENTS): 0.000,
    ("player_pass_attempts", "player_receptions", OPPONENTS): -0.044,
    ("player_pass_attempts", "player_rush_attempts", OPPONENTS): 0.079,
    ("player_pass_attempts", "player_rush_yds", OPPONENTS): 0.073,
    ("player_pass_attempts", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_pass_attempts", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_attempts", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "player_pass_completions", OPPONENTS): -0.087,
    ("player_pass_completions", "player_pass_tds", OPPONENTS): 0.158,
    ("player_pass_completions", "player_pass_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "player_reception_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "player_receptions", OPPONENTS): -0.032,
    ("player_pass_completions", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_completions", "player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_pass_completions", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_completions", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_tds", "player_pass_tds", OPPONENTS): 0.117,
    ("player_pass_tds", "player_pass_yds", OPPONENTS): 0.175,
    ("player_pass_tds", "player_reception_yds", OPPONENTS): 0.072,
    ("player_pass_tds", "player_receptions", OPPONENTS): 0.075,
    ("player_pass_tds", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_tds", "player_rush_yds", OPPONENTS): -0.048,
    ("player_pass_tds", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_pass_tds", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_tds", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_yds", "player_pass_yds", OPPONENTS): 0.093,
    ("player_pass_yds", "player_reception_yds", OPPONENTS): 0.042,
    ("player_pass_yds", "player_receptions", OPPONENTS): 0.000,
    ("player_pass_yds", "player_rush_attempts", OPPONENTS): -0.039,
    ("player_pass_yds", "player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_yds", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_pass_yds", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_yds", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_reception_yds", "player_reception_yds", OPPONENTS): 0.030,
    ("player_reception_yds", "player_receptions", OPPONENTS): 0.000,
    ("player_reception_yds", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_reception_yds", "player_rush_yds", OPPONENTS): 0.000,
    ("player_reception_yds", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_reception_yds", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_reception_yds", "qb:player_rush_yds", OPPONENTS): -0.035,
    ("player_receptions", "player_receptions", OPPONENTS): -0.020,
    ("player_receptions", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_receptions", "player_rush_yds", OPPONENTS): 0.000,
    ("player_receptions", "qb:player_anytime_td", OPPONENTS): 0.000,
    ("player_receptions", "qb:player_rush_attempts", OPPONENTS): 0.000,
    ("player_receptions", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_rush_attempts", "player_rush_attempts", OPPONENTS): -0.253,
    ("player_rush_attempts", "player_rush_yds", OPPONENTS): -0.198,
    ("player_rush_attempts", "qb:player_anytime_td", OPPONENTS): -0.072,
    ("player_rush_attempts", "qb:player_rush_attempts", OPPONENTS): -0.174,
    ("player_rush_attempts", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_rush_yds", "player_rush_yds", OPPONENTS): -0.145,
    ("player_rush_yds", "qb:player_anytime_td", OPPONENTS): -0.066,
    ("player_rush_yds", "qb:player_rush_attempts", OPPONENTS): -0.136,
    ("player_rush_yds", "qb:player_rush_yds", OPPONENTS): 0.000,
    ("player_anytime_td", "player_reception_yds", SAME_PLAYER): 0.386,
    ("player_anytime_td", "player_receptions", SAME_PLAYER): 0.295,
    ("player_anytime_td", "player_rush_attempts", SAME_PLAYER): 0.385,
    ("player_anytime_td", "player_rush_yds", SAME_PLAYER): 0.418,
    ("player_pass_attempts", "player_pass_completions", SAME_PLAYER): 0.865,
    ("player_pass_attempts", "player_pass_tds", SAME_PLAYER): 0.149,
    ("player_pass_attempts", "player_pass_yds", SAME_PLAYER): 0.661,
    ("player_pass_attempts", "qb:player_anytime_td", SAME_PLAYER): 0.000,
    ("player_pass_attempts", "qb:player_rush_attempts", SAME_PLAYER): 0.000,
    ("player_pass_attempts", "qb:player_rush_yds", SAME_PLAYER): 0.137,
    ("player_pass_completions", "player_pass_tds", SAME_PLAYER): 0.299,
    ("player_pass_completions", "player_pass_yds", SAME_PLAYER): 0.774,
    ("player_pass_completions", "qb:player_anytime_td", SAME_PLAYER): 0.000,
    ("player_pass_completions", "qb:player_rush_attempts", SAME_PLAYER): 0.081,
    ("player_pass_completions", "qb:player_rush_yds", SAME_PLAYER): 0.130,
    ("player_pass_tds", "player_pass_yds", SAME_PLAYER): 0.471,
    ("player_pass_tds", "qb:player_anytime_td", SAME_PLAYER): -0.150,
    ("player_pass_tds", "qb:player_rush_attempts", SAME_PLAYER): 0.075,
    ("player_pass_tds", "qb:player_rush_yds", SAME_PLAYER): 0.075,
    ("player_pass_yds", "qb:player_anytime_td", SAME_PLAYER): 0.000,
    ("player_pass_yds", "qb:player_rush_attempts", SAME_PLAYER): 0.000,
    ("player_pass_yds", "qb:player_rush_yds", SAME_PLAYER): 0.000,
    ("player_reception_yds", "player_receptions", SAME_PLAYER): 0.810,
    ("player_receptions", "player_rush_attempts", SAME_PLAYER): 0.000,
    ("player_receptions", "player_rush_yds", SAME_PLAYER): 0.000,
    ("player_rush_attempts", "player_rush_yds", SAME_PLAYER): 0.784,
    ("qb:player_rush_attempts", "qb:player_rush_yds", SAME_PLAYER): 0.689,
    ("player_anytime_td", "player_anytime_td", TEAMMATES): -0.043,
    ("player_anytime_td", "player_pass_attempts", TEAMMATES): -0.038,
    ("player_anytime_td", "player_pass_completions", TEAMMATES): 0.037,
    ("player_anytime_td", "player_pass_tds", TEAMMATES): 0.283,
    ("player_anytime_td", "player_pass_yds", TEAMMATES): 0.129,
    ("player_anytime_td", "player_reception_yds", TEAMMATES): 0.017,
    ("player_anytime_td", "player_receptions", TEAMMATES): -0.009,
    ("player_anytime_td", "player_rush_attempts", TEAMMATES): 0.000,
    ("player_anytime_td", "player_rush_yds", TEAMMATES): 0.000,
    ("player_anytime_td", "qb:player_anytime_td", TEAMMATES): -0.087,
    ("player_anytime_td", "qb:player_rush_attempts", TEAMMATES): 0.000,
    ("player_anytime_td", "qb:player_rush_yds", TEAMMATES): 0.000,
    ("player_pass_attempts", "player_reception_yds", TEAMMATES): 0.239,
    ("player_pass_attempts", "player_receptions", TEAMMATES): 0.312,
    ("player_pass_attempts", "player_rush_attempts", TEAMMATES): -0.212,
    ("player_pass_attempts", "player_rush_yds", TEAMMATES): -0.217,
    ("player_pass_completions", "player_reception_yds", TEAMMATES): 0.286,
    ("player_pass_completions", "player_receptions", TEAMMATES): 0.374,
    ("player_pass_completions", "player_rush_attempts", TEAMMATES): -0.140,
    ("player_pass_completions", "player_rush_yds", TEAMMATES): -0.174,
    ("player_pass_tds", "player_reception_yds", TEAMMATES): 0.164,
    ("player_pass_tds", "player_receptions", TEAMMATES): 0.090,
    ("player_pass_tds", "player_rush_attempts", TEAMMATES): 0.060,
    ("player_pass_tds", "player_rush_yds", TEAMMATES): 0.056,
    ("player_pass_yds", "player_reception_yds", TEAMMATES): 0.387,
    ("player_pass_yds", "player_receptions", TEAMMATES): 0.287,
    ("player_pass_yds", "player_rush_attempts", TEAMMATES): -0.061,
    ("player_pass_yds", "player_rush_yds", TEAMMATES): -0.110,
    ("player_reception_yds", "player_reception_yds", TEAMMATES): 0.000,
    ("player_reception_yds", "player_receptions", TEAMMATES): 0.000,
    ("player_reception_yds", "player_rush_attempts", TEAMMATES): 0.000,
    ("player_reception_yds", "player_rush_yds", TEAMMATES): -0.053,
    ("player_reception_yds", "qb:player_anytime_td", TEAMMATES): 0.000,
    ("player_reception_yds", "qb:player_rush_attempts", TEAMMATES): 0.000,
    ("player_reception_yds", "qb:player_rush_yds", TEAMMATES): 0.000,
    ("player_receptions", "player_receptions", TEAMMATES): 0.036,
    ("player_receptions", "player_rush_attempts", TEAMMATES): -0.062,
    ("player_receptions", "player_rush_yds", TEAMMATES): -0.079,
    ("player_receptions", "qb:player_anytime_td", TEAMMATES): 0.000,
    ("player_receptions", "qb:player_rush_attempts", TEAMMATES): 0.000,
    ("player_receptions", "qb:player_rush_yds", TEAMMATES): 0.000,
    ("player_rush_attempts", "player_rush_attempts", TEAMMATES): -0.081,
    ("player_rush_attempts", "player_rush_yds", TEAMMATES): 0.000,
    ("player_rush_attempts", "qb:player_anytime_td", TEAMMATES): 0.000,
    ("player_rush_attempts", "qb:player_rush_attempts", TEAMMATES): 0.142,
    ("player_rush_attempts", "qb:player_rush_yds", TEAMMATES): 0.000,
    ("player_rush_yds", "player_rush_yds", TEAMMATES): 0.000,
    ("player_rush_yds", "qb:player_anytime_td", TEAMMATES): 0.000,
    ("player_rush_yds", "qb:player_rush_attempts", TEAMMATES): 0.072,
    ("player_rush_yds", "qb:player_rush_yds", TEAMMATES): 0.000,
}

# The outcomes of a prop that count as its over.
_OVERS = frozenset({"over", "yes"})

# Legs from one game with a player prop, and the fair chance that they all win.
Chosen = tuple[tuple[Leg, ...], float]

# The most legs in a same-game parlay with props. Each leg past two leans on the pair
# links holding together, which `scripts/prop_parlay_check.py` checked on held-out seasons,
# and each takes longer to work out. ROADMAP.md, Phase 5, has the figures.
MOST_LEGS = 5
# A parlay of three legs or more with props is grown from the `BEAM` best of one leg
# fewer, with legs from the `POOL` of its game that return the most on average.
POOL = 12
BEAM = 10
# From this many legs, each grown parlay's chance is first worked out roughly, and only
# the `FINALISTS` of its game worth the most are worked out in full: one of five legs takes
# about 40 ms in full.
ROUGH_FROM = 5
FINALISTS = 3

# How many hex digits of its hash `check_version` keeps, as a play's version does.
_VERSION_DIGITS = 16


@dataclass(frozen=True)
class SameGameParlay:
    """Legs from one game, to look up at the book as one parlay."""

    # The moneyline, then the spread, then the total, as many as it has, and then any
    # player props.
    legs: tuple[Leg, ...]
    # The fair chance that all of them win, at the share of it that a narrow win is counted
    # at (`NARROW_WINS`).
    probability: float
    # What the legs' prices multiply to. The book's price for the parlay is its own, and
    # usually shorter.
    separate_price: float
    # The fair price for the parlay cut by what each leg's price keeps for the book: what
    # the legs would make together if the book priced the parlay as it prices the legs.
    # For unlinked legs it is `separate_price`. For a moneyline with a spread, which a
    # book prices as one, it is where the book's price is likelier to be, and so it is for
    # a side with the total the game's link makes likelier together (`link`). A prop's link
    # is an estimate, so one that would make this longer than `separate_price` is not
    # counted. Nor is the share a narrow win is counted at: a book need not have seen it.
    likely_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `likely_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the parlays.
    expected_value: float
    # The link of the game's margin with its points that the fair chance counts, from the
    # favourite's side, where the parlay has legs on both: see `SIDE_TOTAL_LINKS`.
    link: float = 0.0
    # The share of the legs' own chance that a narrow win is counted at: see `NARROW_WINS`.
    share: float = 1.0
    # Legs from other games in the same bet, one from each, which make it an SGP+ or SGPx:
    # see `sgp_plus`. The chance, the prices and the value are then the whole bet's, and the
    # link and the share are those of `legs`.
    others: tuple[Leg, ...] = ()

    @property
    def event(self) -> Event:
        """The game the same-game parlay is on."""
        return self.legs[0].event

    @property
    def every_leg(self) -> tuple[Leg, ...]:
        """Its own legs, then those from other games."""
        return self.legs + self.others

    @property
    def events(self) -> tuple[Event, ...]:
        """Every game it is on, its own first."""
        return (self.event, *(leg.event for leg in self.others))

    @property
    def event_ids(self) -> list[str]:
        """The odds provider's id of each game it is on, its own first."""
        return [event.event_id for event in self.events]

    @property
    def linked(self) -> bool:
        """Whether a moneyline and a spread are among the legs, which the margin links."""
        return {MONEYLINE, SPREADS} <= {leg.market for leg in self.legs}

    @property
    def has_prop(self) -> bool:
        """Whether one of the legs is a player prop."""
        return any(leg.market not in FEATURED_MARKETS for leg in self.legs)


@dataclass(frozen=True)
class SameGameCheck:
    """What a price the owner was offered for a parlay is worth with the boost."""

    parlay: SameGameParlay
    # The price offered, in decimal odds.
    price: float
    stake: float
    expected_value: float
    # Whether the price is inside the promotion's odds limits.
    qualifies: bool

    @property
    def worth_taking(self) -> bool:
        return self.qualifies and self.expected_value > 0.0


def joint_chance(side: Leg, total: Leg, link: float | None = None) -> float:
    """The fair chance that a game's side and its total both win."""
    return chance((side, total), link)


def chance(legs: Sequence[Leg], link: float | None = None) -> float:
    """The fair chance that legs from one game, each a side or a total, all win.

    The legs on the margin win together where all of their lines are cleared, and so do
    the legs on the points. Legs whose lines cannot all be cleared, such as one team's
    moneyline with the other's points given, never win together. `link` is the
    correlation of the favourite's margin with the points, so it counts for the favourite
    with the over and for the underdog with the under. Left out, it is the link of the
    game's band for these legs, as `link_for` finds it, and a ValueError where the band is
    not known. Which legs that link was measured for, and so are listed, is `_measured`'s
    to say.
    """
    margin = [leg for leg in legs if leg.market in SIDES]
    points = [leg for leg in legs if leg.market == TOTALS]
    if len(margin) + len(points) != len(legs):
        raise ValueError("a same-game parlay here has only sides and totals")
    if link is None:
        link = link_for(legs)
        if link is None:
            raise ValueError("how this game's margin goes with its points was not measured")
    # The margin is counted from the side of the team the first leg on it names, so the
    # legs alone say which way it runs.
    ours = _team(margin)
    first = _range(margin, ours)
    second = _range(points, _over)
    if first is None or second is None:
        return 0.0
    # The link is counted from the favourite's side, so it turns over when that team is
    # the underdog.
    if margin and not _favoured(margin, ours):
        link = -link
    return copula.rectangle(first, second, link)


def _team(margin: Sequence[Leg]) -> Callable[[Leg], bool]:
    """Whether a leg on the margin is for the team the first of them names."""
    team = margin[0].outcome.name.casefold() if margin else ""

    def ours(leg: Leg) -> bool:
        return leg.outcome.name.casefold() == team

    return ours


def side_total_band(event: Event, spread: float | None) -> Band | None:
    """How a game's margin goes with its points, as `SIDE_TOTAL_LINKS` has it for its
    sport, where the favourite gives `spread` points.

    None for a sport that was not measured, or one with bands of the spread when no spread
    is known.
    """
    bands = SIDE_TOTAL_LINKS.get(event.sport)
    if bands is None:
        return None
    if len(bands) == 1:
        return bands[0]
    if spread is None:
        return None
    return next(band for band in bands if abs(spread) <= band.top)


def game_spread(legs: Sequence[Leg]) -> float | None:
    """The points the favourite gives in the legs' game: a spread's among the legs, or else
    the middle of those the game's books were read at. None where no spread was read."""
    for leg in legs:
        if leg.market == SPREADS and leg.outcome.point is not None:
            return abs(leg.outcome.point)
    points = [
        abs(outcome.point)
        for book in (legs[0].event.books if legs else ())
        if (market := book.market(SPREADS)) is not None
        for outcome in market.outcomes
        if outcome.point is not None
    ]
    return statistics.median(points) if points else None


# Legs all on the margin or all on the points, which no link joins.
APART = Band(math.inf, 0.0)


def band_for(legs: Sequence[Leg]) -> Band | None:
    """How the margin goes with the points for legs from one game: `APART` where they are
    all on one of the two, and otherwise the game's band, as `side_total_band` finds it."""
    markets = {leg.market for leg in legs}
    if not markets & SIDES or TOTALS not in markets:
        return APART
    return side_total_band(legs[0].event, game_spread(legs))


def link_for(legs: Sequence[Leg]) -> float | None:
    """The link of the margin with the points for legs from one game, from `band_for`, or
    None where the band is not known. It is the band's link for winning where it has one and
    the legs are not won where a spread is. See `_measured` for the legs it was measured
    for."""
    band = band_for(legs)
    if band is None:
        return None
    if band.winning is None or _covering([leg for leg in legs if leg.market in SIDES]):
        return band.link
    return band.winning


def _covering(margin: Sequence[Leg]) -> bool:
    """Whether legs on the margin win where a spread among them does: a spread alone, or
    beside a moneyline that does not narrow it, as the favourite's beside its own does not."""
    ours = _team(margin)
    spreads = [leg for leg in margin if leg.market == SPREADS]
    return bool(spreads) and _range(margin, ours) == _range(spreads, ours)


def _link_holds(legs: Sequence[Leg], band: Band) -> bool:
    """Whether the band's link was measured for the legs.

    Where a moneyline was not found to go with the total at the band's link, the legs on
    the margin must win where a spread among them does: a moneyline beside its own team's
    spread, which it does not narrow, but not one alone or with the other team's. Where
    the band leans, only the legs its lean makes likelier together are listed
    (`_likelier`). Where the link is counted, in college football past 21 points, a game
    with a team from outside FBS, which the tool cannot tell apart, was linked more
    strongly, so the others would be counted too likely. Where the link is 0 and the band
    leans, the others would be counted likelier than the data say, and those listed may be
    counted a little less likely than they are.
    """
    margin = [leg for leg in legs if leg.market in SIDES]
    points = [leg for leg in legs if leg.market == TOTALS]
    if not margin or not points:
        return True
    if band.lean and not _likelier(margin, points, band.lean):
        return False
    return band.moneyline or _covering(margin)


def _likelier(margin: Sequence[Leg], points: Sequence[Leg], lean: int) -> bool:
    """Whether a link that leans `lean`'s way, from the favourite's side, makes legs on the
    margin and on the points likelier to win together than unlinked.

    Leaning 1, the favourite's side, won on the top of its margin, goes with the over, and
    the underdog's with the under; leaning -1, the other way. It is the sign of the chance's
    slope where the link is 0 (`_slope`).

    The favourite winning by less than the points is won on a part between, so which way
    it leans turns on how winning and covering each go with the points, and those were not
    measured closely enough to say. In college basketball from 5 to 10 points, winning with
    the over measured -0.043 ± 0.015 and covering -0.031 ± 0.013: counted apart, they put
    it with the over, where one link for both would list it, a little less likely than
    unlinked for a favourite of 75% or less. Past 20, winning measured +0.124 ± 0.128. So
    where a band leans it is not listed with the points, rather than risk counting it
    likelier.
    """
    ours = _team(margin)
    first, second = _range(margin, ours), _range(points, _over)
    if first is None or second is None:
        # They never win together.
        return False
    if first[0] > 0.0 and first[1] < 1.0:
        # A part between: the favourite winning by less than the points.
        return False
    if not _favoured(margin, ours):
        lean = -lean
    return lean * _slope(first) * _slope(second) > 0.0


def _slope(part: tuple[float, float]) -> float:
    """A number's share in how the chance that it lands in `part`, a range on the scale of
    chances, together with a second number moves as a link between the two grows from 0:
    the normal density at the part's top less that at its bottom. The chance moves at the
    two numbers' shares multiplied. Below 0 for a top part, above 0 for a bottom part, and
    for a part between, the sign of the end it is centred towards."""
    low, top = part
    return _density(top) - _density(low)


def _density(chance: float) -> float:
    """The standard normal density at the point below which `chance` of it lies: 0 at
    either end."""
    if chance <= 0.0 or chance >= 1.0:
        return 0.0
    return _NORMAL.pdf(_NORMAL.inv_cdf(chance))


def _measured(legs: Sequence[Leg], band: Band) -> bool:
    """Whether the legs' chance rests on what was checked for their sport: the band's link
    (`_link_holds`), and a moneyline with the other team's spread only in the sports of
    `NARROW_WINS`."""
    if _narrow(legs) and legs[0].event.sport not in NARROW_WINS:
        return False
    return _link_holds(legs, band)


def _narrow(legs: Sequence[Leg]) -> bool:
    """Whether the legs have one team's moneyline and the other's spread, which win together
    only when the favourite wins by less than the points."""
    names = {leg.market: leg.outcome.name.casefold() for leg in legs if leg.market in SIDES}
    return len(names) == len(SIDES) and names[MONEYLINE] != names[SPREADS]


def narrow_share(legs: Sequence[Leg]) -> float:
    """The share of their own chance that legs from one game are counted at: what
    `NARROW_WINS` has for a narrow win at its spread, and 1 for any others."""
    spread = game_spread(legs)
    if spread is None or not _narrow(legs):
        return 1.0
    bands = NARROW_WINS.get(legs[0].event.sport, ())
    return next((band.share for band in bands if spread <= band.top), 1.0)


def latent_joint(first: float, second: float, link: float) -> float:
    """The chance that two outcomes both win, from their chances and a latent link.

    Each outcome is counted as a normal variable falling below the point that gives its
    chance, and `link` is the correlation of the two variables. Unlike a correlation of
    the outcomes themselves, it carries from one line to another: a line far from the
    middle of a player's range is linked by less, counted as won or lost.
    """
    return copula.rectangle((0.0, first), (0.0, second), link)


def sides_chance(moneyline: Leg, spread: Leg) -> float | None:
    """The fair chance that a team's moneyline and a spread from the same game both win.

    The final margin settles both, so no link has to be measured. For one team, covering a
    spread it gives means it has won, and winning means it has covered a spread it gets,
    so both win at the smaller chance. A favourite's moneyline with the underdog's spread
    wins only when the favourite wins by less than the points, and since one of the two
    always wins, that is the two chances added less 1. None when the pair can never win:
    the underdog's moneyline with the favourite's spread, or two chances too small to
    overlap. Also None for a spread on a whole number, where a push on the spread changes
    what the parlay pays. A tie, which each book settles a moneyline on by its own rules,
    is left out: it is rare, and `scripts/same_game_sides.py` checks these chances on past
    games without it.
    """
    if _pushes((moneyline, spread)):
        return None
    joint = chance((moneyline, spread))
    return joint if joint > 0.0 else None


def _pushes(legs: Sequence[Leg]) -> bool:
    """Whether legs that include a moneyline have a spread on a whole number, which can
    push and change what the parlay pays."""
    if not any(leg.market == MONEYLINE for leg in legs):
        return False
    return any(
        leg.market == SPREADS and (leg.outcome.point is None or leg.outcome.point.is_integer())
        for leg in legs
    )


def _range(legs: Sequence[Leg], high: Callable[[Leg], bool]) -> tuple[float, float] | None:
    """Where legs on one number all win, on the scale of chances, or None for nowhere.

    A leg won above its line wins on the top part of the scale as long as its chance, and
    one won below it on the bottom part. Legs whose lines leave no number that clears
    them all never win together, whatever their chances.
    """
    low, top = 0.0, 1.0
    floor, ceiling = -math.inf, math.inf
    for leg in legs:
        above = high(leg)
        line = _line(leg, above)
        if above:
            low = max(low, 1.0 - leg.probability)
            floor = max(floor, line)
        else:
            top = min(top, leg.probability)
            ceiling = min(ceiling, line)
    if floor >= ceiling or low >= top:
        return None
    return (low, top)


def _line(leg: Leg, above: bool) -> float:
    """The number a leg is won above or below: one team's margin, or the points. `above`
    says whether the leg is won above it, which for a side means it is that team's."""
    point = leg.outcome.point or 0.0
    if leg.market == TOTALS:
        return point
    if leg.market == MONEYLINE:
        return 0.0
    # The team giving 3.5 points covers when it wins by more than 3.5, and the other team
    # getting 3.5 covers when the first wins by less than 3.5.
    return -point if above else point


def _over(leg: Leg) -> bool:
    return leg.outcome.name.casefold() == "over"


def _favoured(margin: Sequence[Leg], ours: Callable[[Leg], bool]) -> bool:
    """Whether the team the margin is counted for is the favourite, read from a spread
    when there is one."""
    spreads = [leg for leg in margin if leg.market == SPREADS]
    leg = (spreads or list(margin))[0]
    return _favourite(leg) == ours(leg)


def _favourite(leg: Leg) -> bool:
    """Whether a side is the favourite's: giving points, or likelier than not to win."""
    point = leg.outcome.point
    if leg.market == SPREADS and point is not None and point != 0.0:
        return point < 0.0
    return leg.probability > 0.5  # noqa: PLR2004 - an even chance splits the two sides


def break_even(probability: float, boost: float) -> float:
    """The shortest decimal price at which a boosted bet with this chance breaks even.

    `boost` is a share: 0.3 is a 30% boost on the profit. A cap on the extra winnings
    lowers the stake, not the price, so it does not move this.
    """
    return 1.0 + (1.0 / probability - 1.0) / (1.0 + boost)


def lists_same_game(promotion: ParlayBoost) -> bool:
    """Whether the promotion covers a sport its same-game parlays can be listed in: one
    where the links between their legs were measured."""
    return bool(MEASURED_SPORTS & set(promotion.sports))


def needs_spread(promotion: ParlayBoost, sport: str, markets: Collection[str]) -> bool:
    """Whether the promotion's same-game parlays in `sport` need its games' spreads read
    beside `markets`, the ones it reads there.

    Where the sport's side goes with its total by band of the spread, a moneyline with the
    total is listed only once the game's spread is known (`side_total_band`), and a
    promotion that names no spread would otherwise list none, or list one only when another
    promotion happened to read the spreads.
    """
    return (
        promotion.parlay_type != "across_games"
        and len(SIDE_TOTAL_LINKS.get(sport, ())) > 1
        and (promotion.boost_for(2) is not None or bool(sgp_plus_boosts(promotion)))
        and {MONEYLINE, TOTALS} <= set(markets)
        and SPREADS not in markets
    )


def sgp_plus_boosts(promotion: ParlayBoost) -> dict[int, float]:
    """Each number of legs an SGP+ or SGPx can have under the promotion, with the boost it
    earns as a share. It has three legs at least, two from one game and one from another, and
    `MOST_LEGS` at most. None for a promotion that does not take one."""
    if not promotion.sgp_plus:
        return {}
    found = {count: promotion.boost_for(count) for count in range(3, MOST_LEGS + 1)}
    return {count: boost / 100.0 for count, boost in found.items() if boost is not None}


def covers_prop_sport(promotion: ParlayBoost) -> bool:
    """Whether the promotion covers a sport whose player props can go in its same-game
    parlays: one where how a prop goes with its game was measured."""
    return bool(PROP_SPORTS & set(promotion.sports))


def candidates(
    promotion: ParlayBoost, legs: Sequence[Leg], players: Players | None = None
) -> tuple[SameGameParlay, ...]:
    """Parlays to look up: for each size the promotion boosts, up to `SHOWN`, each the
    best of its game, best first, the shorter parlays before the longer ones.

    None when the promotion boosts no parlay of two legs to `MOST_LEGS`, or covers no sport
    the parlays were checked in. A leg shorter than the promotion's shortest leg is left
    out, and so is a parlay whose likely price is shorter than its shortest, since the
    book's own price is usually shorter still, or one that would need a price longer than
    its longest to be worth taking. A parlay whose likely price is past its longest is
    kept: the book's own price may fall inside. A moneyline with a spread on a whole
    number is left out, since a push on the spread changes what the parlay pays.

    A player prop is used only with `players`, in a sport in `PROP_SPORTS`, where its
    player is found on one of the game's two teams at a position its links were measured
    for. Past three legs, every parlay has one: a game's sides and total give three legs at
    most.
    """
    if not lists_same_game(promotion):
        return ()
    boosts: dict[int, float] = {}
    for count in range(2, MOST_LEGS + 1):
        boost = promotion.boost_for(count)
        if boost is not None:
            boosts[count] = boost / 100.0
    games = _by_game(promotion, legs)
    with_props = {
        event_id: _prop_parlays(promotion, pieces, boosts)
        for event_id, pieces in _pieces(promotion, legs, games, players).items()
    }
    found: list[SameGameParlay] = []
    for count, boost in boosts.items():
        props = {event_id: sizes.get(count, []) for event_id, sizes in with_props.items()}
        found += _best(promotion, games, BUILDS.get(count, ()), boost, props)[:SHOWN]
    return tuple(found)


def game_parlays(
    promotion: ParlayBoost,
    legs: Sequence[Leg],
    players: Players | None,
    boosts: Mapping[int, float],
) -> list[list[SameGameParlay]]:
    """Every same-game parlay each game could put in an SGP+ of a number of legs in `boosts`,
    a list for each game that has any: those `candidates` would weigh, of two legs up to one
    fewer than the longest.

    The promotion's odds limits are the whole bet's price, which the legs from other games
    lengthen, so they are left out here.
    """
    if not boosts:
        return []
    alone = promotion.model_copy(update={"min_odds": None, "max_odds": None})
    boost = max(boosts.values())
    sizes = dict.fromkeys(range(2, max(boosts)), boost)
    games = _by_game(alone, legs)
    props = {
        event_id: _prop_parlays(alone, pieces, sizes)
        for event_id, pieces in _pieces(alone, legs, games, players).items()
    }
    found = []
    for event_id in {**dict.fromkeys(games), **dict.fromkeys(props)}:
        markets, with_props = games.get(event_id, {}), props.get(event_id, {})
        parlays = [
            parlay
            for size in sizes
            for parlay in _each(
                alone, markets, BUILDS.get(size, ()), boost, with_props.get(size, ())
            )
        ]
        if parlays:
            found.append(parlays)
    return found


def _by_game(promotion: ParlayBoost, legs: Sequence[Leg]) -> dict[str, dict[str, list[Leg]]]:
    """The legs that can go in a same-game parlay, by game and then by market."""
    floor = promotion.min_leg_price
    games: dict[str, dict[str, list[Leg]]] = {}
    for leg in legs:
        if (
            leg.event.sport in MEASURED_SPORTS
            and (leg.market in SIDES or leg.market == TOTALS)
            and (floor is None or leg.price >= floor)
        ):
            games.setdefault(leg.event.event_id, {}).setdefault(leg.market, []).append(leg)
    return games


@dataclass(frozen=True)
class _Piece:
    """A leg that can go in a same-game parlay with props, with what its links need."""

    leg: Leg
    # The player's team for a prop, the team for a side, and nothing for a total.
    team: str
    # The key its links are kept under: its market for a side or a total, and a prop's
    # `link_key`.
    key: str

    @property
    def prop(self) -> bool:
        return self.leg.market not in FEATURED_MARKETS


def _pieces(
    promotion: ParlayBoost,
    legs: Sequence[Leg],
    games: Mapping[str, Mapping[str, Sequence[Leg]]],
    players: Players | None,
) -> dict[str, list[_Piece]]:
    """Each game's sides and total, then its props that could be placed, for each game
    with a prop in a sport in `PROP_SPORTS`. None without `players`."""
    if players is None:
        return {}
    floor = promotion.min_leg_price
    # Worked out once for a game, as it goes through every price.
    apart: dict[str, frozenset[str]] = {}
    placed: dict[str, list[_Piece]] = {}
    for prop in legs:
        if (
            prop.event.sport not in PROP_SPORTS
            or family(prop.market) not in PROP_LINKS
            or (floor is not None and prop.price < floor)
        ):
            continue
        event_id = prop.event.event_id
        if event_id not in apart:
            apart[event_id] = told_apart(prop.event)
        piece = _placed(prop, players, apart[event_id])
        if piece is not None:
            placed.setdefault(event_id, []).append(piece)
    found: dict[str, list[_Piece]] = {}
    for event_id, props in placed.items():
        markets = games.get(event_id, {})
        found[event_id] = [
            *(
                _Piece(leg, leg.outcome.name, leg.market)
                for market in (MONEYLINE, SPREADS)
                for leg in markets.get(market, ())
            ),
            *(_Piece(leg, "", TOTALS) for leg in markets.get(TOTALS, ())),
            *props,
        ]
    return found


def link_key(market: str, position: str) -> str:
    """The key a prop's links are kept under: its market's family, with `QUARTERBACK` in
    front for a quarterback's rushing."""
    base = family(market)
    return QUARTERBACK + base if position in _PASSER and base in QB_RUSHING else base


def _placed(prop: Leg, players: Players, apart: Collection[str]) -> _Piece | None:
    """The prop with its player's team and link key, where their position's links were
    measured."""
    name = prop.outcome.description
    found = players.find(name, prop.event, apart) if name else None
    if found is None:
        return None
    key = link_key(prop.market, found.position)
    if found.position not in PROP_POSITIONS.get(key, frozenset()):
        return None
    return _Piece(prop, found.team, key)


def _prop_parlays(
    promotion: ParlayBoost, pieces: Sequence[_Piece], boosts: Mapping[int, float]
) -> dict[int, list[Chosen]]:
    """A game's parlays with a prop, with the fair chance of each, by number of legs.

    Every pair is tried. Longer parlays are grown from the best of the next size down,
    from the `POOL` legs that return the most on average, `BEAM` at a time, so past two
    legs it is a search and not a proof. From `ROUGH_FROM` legs only the `FINALISTS` worth
    the most with the promotion's boost and limits are kept, their chances in full.
    """
    found: dict[int, list[Chosen]] = {}
    if 2 in boosts:  # noqa: PLR2004 - a pair is the shortest parlay
        found[2] = [
            (
                _ordered((first, second)),
                latent_joint(first.leg.probability, second.leg.probability, link),
            )
            for first, second in combinations(pieces, 2)
            if (first.prop or second.prop) and (link := _pair_link(first, second)) is not None
        ]
    most = max(boosts, default=2)
    if most < 3:  # noqa: PLR2004 - longer parlays are grown below
        return found
    pool = sorted(pieces, key=lambda piece: -piece.leg.fair_return)[:POOL]
    links = {
        (first, second): _pair_link(pool[first], pool[second])
        for first, second in combinations(range(len(pool)), 2)
    }
    level: dict[tuple[int, ...], float] = {
        pair: latent_joint(pool[pair[0]].leg.probability, pool[pair[1]].leg.probability, link)
        for pair, link in links.items()
        if link is not None
    }
    for size in range(3, most + 1):
        boost = boosts.get(size - 1, max(boosts.values()))
        rough = size >= ROUGH_FROM
        level = _grow(level, links, pool, boost, rough=rough)
        if rough:
            level = _finalists(promotion, level, links, pool, boosts.get(size, boost))
        if size in boosts:
            found[size] = [
                (_ordered([pool[index] for index in chosen]), probability)
                for chosen, probability in level.items()
            ]
    return found


def _grow(
    level: Mapping[tuple[int, ...], float],
    links: Mapping[tuple[int, int], float | None],
    pool: Sequence[_Piece],
    boost: float,
    *,
    rough: bool,
) -> dict[tuple[int, ...], float]:
    """Parlays a leg longer, grown from the `BEAM` of `level` that return the most with
    `boost`, each with its fair chance, worked out roughly with `rough`."""

    def worth(item: tuple[tuple[int, ...], float]) -> float:
        return -_boosted_return([pool[index].leg for index in item[0]], item[1], boost)

    grown: dict[tuple[int, ...], float] = {}
    for chosen, _ in sorted(level.items(), key=worth)[:BEAM]:
        for extra in range(len(pool)):
            together = tuple(sorted((*chosen, extra)))
            if extra in chosen or together in grown or not _fits([pool[i] for i in together]):
                continue
            probability = _together(together, links, pool, rough=rough)
            if probability is not None:
                grown[together] = probability
    return grown


def _finalists(
    promotion: ParlayBoost,
    grown: Mapping[tuple[int, ...], float],
    links: Mapping[tuple[int, int], float | None],
    pool: Sequence[_Piece],
    boost: float,
) -> dict[tuple[int, ...], float]:
    """The `FINALISTS` of the grown parlays worth the most at their rough chances, as
    `_parlay` values them, with their chances worked out in full."""
    valued = []
    for chosen, probability in grown.items():
        parlay = _parlay(promotion, _ordered([pool[index] for index in chosen]), boost, probability)
        if parlay is not None:
            valued.append((parlay.expected_value, chosen))
    valued.sort(key=lambda item: -item[0])
    found: dict[tuple[int, ...], float] = {}
    for _, chosen in valued[:FINALISTS]:
        full = _together(chosen, links, pool)
        if full is not None:
            found[chosen] = full
    return found


def _fits(pieces: Sequence[_Piece]) -> bool:
    """Whether a game's legs can go in one parlay with a prop: one total at most, and one
    side, or a moneyline with a spread, which the margin settles together (`_margin`)."""
    sides = sorted(piece.leg.market for piece in pieces if piece.leg.market in SIDES)
    totals = sum(piece.leg.market == TOTALS for piece in pieces)
    return (len(sides) <= 1 or sides == [MONEYLINE, SPREADS]) and totals <= 1


def _together(
    chosen: Sequence[int],
    links: Mapping[tuple[int, int], float | None],
    pool: Sequence[_Piece],
    *,
    rough: bool = False,
) -> float | None:
    """The fair chance that the chosen legs all win, or None where a pair of them was not
    measured or their links cannot all hold at once. `rough` is quicker, for ranking."""
    sides = [index for index in chosen if pool[index].leg.market in SIDES]
    if len(sides) > 1:
        return _margin(chosen, sides, links, pool, rough=rough)
    matrix = [[1.0] * len(chosen) for _ in chosen]
    for a, b in combinations(range(len(chosen)), 2):
        link = links[(chosen[a], chosen[b])]
        if link is None:
            return None
        matrix[a][b] = matrix[b][a] = link
    if not copula.positive_definite(matrix):
        return None
    return copula.below_all([pool[index].leg.probability for index in chosen], matrix, rough=rough)


def _margin(
    chosen: Sequence[int],
    sides: Sequence[int],
    links: Mapping[tuple[int, int], float | None],
    pool: Sequence[_Piece],
    *,
    rough: bool,
) -> float | None:
    """The fair chance that a moneyline and a spread win with the other chosen legs.

    The final margin settles both. For one team, the less likely of the two wins only
    when the other does, so the parlay's chance is that leg's with the rest, linked as
    measured. The favourite's moneyline with the underdog's spread wins when the favourite
    wins by less than the points. The props' links with that narrow win were measured as
    no better than none (`scripts/narrow_win_prop.py`), and the margin with the total as
    unlinked in the one sport props are paired in (`SIDE_TOTAL_LINKS`, `PROP_SPORTS`), so
    its chance and the rest's multiply. The underdog's moneyline
    with the favourite's spread never wins: None. So does a spread on a whole number, where
    a push changes what the parlay pays: it would be left out of the list in the end, and
    left in, it can take the search's place from parlays that could be listed.
    """
    if _pushes([pool[index].leg for index in sides]):
        return None
    moneyline, spread = sorted(sides, key=lambda index: pool[index].leg.market != MONEYLINE)
    if pool[moneyline].leg.outcome.name == pool[spread].leg.outcome.name:
        likelier = max(sides, key=lambda index: pool[index].leg.probability)
        return _together([index for index in chosen if index != likelier], links, pool, rough=rough)
    narrow = sides_chance(pool[moneyline].leg, pool[spread].leg)
    if narrow is None:
        return None
    rest = _together([index for index in chosen if index not in sides], links, pool, rough=rough)
    return None if rest is None else narrow * rest


def _boosted_return(legs: Sequence[Leg], probability: float, boost: float) -> float:
    """What a dollar on the legs returns on average with the boost, at their likely price
    and with no limit: how the search ranks a parlay it may still grow. Nothing for legs
    whose link leaves no chance that they all win."""
    if probability <= 0.0:
        return 0.0
    price = valuation.parlay_price([leg.price for leg in legs])
    likely = min(math.prod(leg.fair_return for leg in legs) / probability, price)
    return probability * (1.0 + (likely - 1.0) * (1.0 + boost))


def _ordered(pieces: Sequence[_Piece]) -> tuple[Leg, ...]:
    """The legs in the order a parlay lists them: the side, the total, then the props."""
    rank = {MONEYLINE: 0, SPREADS: 1, TOTALS: 2}
    return tuple(
        piece.leg for piece in sorted(pieces, key=lambda piece: rank.get(piece.leg.market, 3))
    )


def _pair_link(first: _Piece, second: _Piece) -> float | None:
    """The latent link of two legs of one game that both win, as `latent_joint` takes it.

    None where the pair was not measured: two sides, two totals, or two props `PROP_PAIR_LINKS`
    does not have, which include two lines of one player's market.
    """
    if first.prop and second.prop:
        return _props_link(first, second)
    if first.prop or second.prop:
        prop, game = (first, second) if first.prop else (second, first)
        return _prop_game_link(prop, game.leg)
    if {first.leg.market, second.leg.market} in ({MONEYLINE, TOTALS}, {SPREADS, TOTALS}):
        side, total = (first, second) if first.leg.market in SIDES else (second, first)
        band = band_for((side.leg, total.leg))
        if band is None or not _link_holds((side.leg, total.leg), band):
            return None
        # The link is counted from the favourite's margin with the over.
        link = link_for((side.leg, total.leg)) or 0.0
        return link if _favourite(side.leg) == _over(total.leg) else -link
    return None


def _prop_game_link(prop: _Piece, leg: Leg) -> float:
    """The latent link of a prop with its game's total or a side, both winning."""
    links = PROP_LINKS[prop.key]
    over = _prop_over(prop.leg)
    if leg.market == TOTALS:
        return links[TOTALS] * (1.0 if over == _over(leg) else -1.0)
    # A side is the player's own team's or the other team's.
    own_team = leg.outcome.name == prop.team
    return links[leg.market] * (1.0 if over == own_team else -1.0)


def _props_link(first: _Piece, second: _Piece) -> float | None:
    """The latent link of two props of one game, both winning, from each one's link key,
    side and team. None where the pair was not measured."""
    if first.team != second.team:
        relation = OPPONENTS
    elif first.leg.outcome.description == second.leg.outcome.description:
        relation = SAME_PLAYER
    else:
        relation = TEAMMATES
    low, high = sorted((first.key, second.key))
    link = PROP_PAIR_LINKS.get((low, high, relation))
    if link is None:
        return None
    return link if _prop_over(first.leg) == _prop_over(second.leg) else -link


def _prop_over(prop: Leg) -> bool:
    """Whether a prop's outcome is its over, or for an anytime touchdown its "Yes"."""
    return prop.outcome.name.casefold() in _OVERS


def _best(
    promotion: ParlayBoost,
    games: dict[str, dict[str, list[Leg]]],
    builds: tuple[tuple[str, ...], ...],
    boost: float,
    props: Mapping[str, Sequence[Chosen]],
) -> list[SameGameParlay]:
    """The best parlay of each game from these builds and its parlays with props, best
    first."""
    best: dict[str, SameGameParlay] = {}
    # A game with only props read has parlays of its props alone.
    for event_id in {**dict.fromkeys(games), **dict.fromkeys(props)}:
        markets = games.get(event_id, {})
        for parlay in _each(promotion, markets, builds, boost, props.get(event_id, ())):
            held = best.get(event_id)
            if held is None or parlay.expected_value > held.expected_value:
                best[event_id] = parlay
    return sorted(best.values(), key=lambda parlay: -parlay.expected_value)


def _each(
    promotion: ParlayBoost,
    markets: Mapping[str, Sequence[Leg]],
    builds: tuple[tuple[str, ...], ...],
    boost: float,
    props: Sequence[Chosen],
) -> Iterator[SameGameParlay]:
    """Each parlay of one game from these builds, then its parlays with props, that fits the
    promotion."""
    chosen: list[tuple[Sequence[Leg], float | None]] = [
        (legs, None)
        for build in builds
        for legs in product(*(markets.get(market, ()) for market in build))
    ]
    for legs, probability in [*chosen, *props]:
        parlay = _parlay(promotion, legs, boost, probability)
        if parlay is not None:
            yield parlay


def _parlay(
    promotion: ParlayBoost, legs: Sequence[Leg], boost: float, probability: float | None = None
) -> SameGameParlay | None:
    """The parlay with its prices and value. `probability` is given for a parlay with a
    prop, and otherwise found from the legs, with the link of the game's margin with its
    points and the share a narrow win is counted at. Legs whose chance was not checked for
    their sport give none: see `side_total_band` and `_measured`."""
    if _pushes(legs):
        return None
    link, share = 0.0, 1.0
    if probability is None:
        band = band_for(legs)
        if band is None or not _measured(legs, band):
            return None
        link = link_for(legs) or 0.0
        probability, share = chance(legs, link), narrow_share(legs)
    if probability <= 0.0:
        # The legs cannot all win, or the books' chances leave no room for it.
        return None
    price = valuation.parlay_price([leg.price for leg in legs])
    # From the legs' own chances: the share a narrow win is counted at was seen on past
    # games, and a book need not pay more for it.
    likely = math.prod(leg.fair_return for leg in legs) / probability
    probability *= share
    if any(leg.market not in FEATURED_MARKETS for leg in legs):
        # A prop's link is measured, not certain, so it is not counted on to lengthen it.
        likely = min(likely, price)
    valued = worth(promotion, boost, probability, likely)
    if valued is None:
        return None
    needed, value = valued
    return SameGameParlay(tuple(legs), probability, price, likely, needed, value, link, share)


def worth(
    promotion: ParlayBoost, boost: float, probability: float, likely: float
) -> tuple[float, float] | None:
    """The shortest price worth taking for a parlay with this fair chance, and its expected
    value at its likely price, or None where it does not fit the promotion's odds limits."""
    if likely <= 1.0:
        # Short legs that nearly always win together come to less than the stake back once
        # their link is counted, which is no price a book could offer.
        return None
    low, high = promotion.min_price, promotion.max_price
    if low is not None and likely < low:
        # The book's own price is usually shorter still, so it would not qualify either.
        return None
    # A price shorter than the promotion's shortest gets no boost, so it is not worth
    # taking however long the break-even price is.
    needed = max(break_even(probability, boost), low or 1.0)
    if high is not None and needed > high:
        # No price inside the limits is worth taking.
        return None
    # The legs may come to more than the longest price allowed, where the boost would not
    # apply, while the book's own, shorter price falls inside. The parlay is ranked at the
    # longest price it could be offered and boosted at.
    best = likely if high is None else min(likely, high)
    stake = valuation.largest_boosted_stake(best, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, best, boost, promotion.max_extra).expected_value(
        probability
    )
    return needed, value


def boost_for(promotion: ParlayBoost, parlay: SameGameParlay) -> float:
    """The boost the promotion gives the parlay, as a percentage."""
    return promotion.boost_for(len(parlay.every_leg)) or 0.0


def at_likely_price(promotion: ParlayBoost, parlay: SameGameParlay) -> SameGameCheck:
    """What the parlay is worth at the price it is ranked at: its likely price, or the
    longest the promotion allows where that is shorter."""
    high = promotion.max_price
    price = parlay.likely_price if high is None else min(parlay.likely_price, high)
    return check(promotion, parlay, price)


def check_version(promotion: ParlayBoost, parlay: SameGameParlay) -> str:
    """A short hash of what a check of the parlay goes by beside the price typed: every figure
    that the prices make of it, when its games start, which the command that logs it gives, and
    the promotion as the owner's file has it.

    A page compares a check's with the parlay's as it now lists it, so a check made against
    other prices, another day for a game or other terms under the same name does not stay. New
    prices that change nothing keep it, and it says nothing of how long ago they were seen.
    """
    figures = (parlay.probability, parlay.separate_price, parlay.likely_price, parlay.break_even)
    kickoffs = [event.kickoff.isoformat() for event in parlay.events]
    held = f"{figures!r} {kickoffs!r} {promotion.model_dump_json()}"
    return hashlib.sha256(held.encode("utf-8")).hexdigest()[:_VERSION_DIGITS]


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the parlay, is worth with the boost."""
    boost = boost_for(promotion, parlay) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
