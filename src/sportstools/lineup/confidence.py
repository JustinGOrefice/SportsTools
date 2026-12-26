"""The confidence in a start/sit call: the probability one player outscores another.

Each player's score is treated as a normal distribution around his projected points, with
the projection's spread as its standard deviation. The scores of two players in different
games are independent, and those of two players in the same game are linked by
`SAME_GAME_LINK`, which is zero, or by one of `DEFENCE_LINKS` when one of them is a team
defence (`same_game_link`). This is version 1 of the definition in ROADMAP.md. The
backtest of Phase 7 measures the figures' calibration on past seasons, with made-up leagues
and only the players who went on to play.
"""

import math
from collections.abc import Mapping

from sportstools.projections.models import TEAM_DEFENCE

# A call this close to 50% either way is a coin flip.
COIN_FLIP_MARGIN = 0.05

EVEN = 0.5

# How far the scores of two players in the same game rise and fall together, as teammates
# or as opponents: the correlation between the two misses, from -1 to 1. At 0 the scores
# are independent, above 0 a call between the two is surer than their spreads alone say,
# and below 0 it is less sure. Across the 2025 and 2026 seasons the misses of two players
# in one game, among pairs who could meet in one call, had nothing in common: a link of
# 0.00, give or take 0.01, measured with the backtest's code on 2026-12-10. Teammates came
# out at -0.03 and opponents at +0.03, which moves no call by as much as half a point.
# Over the 2013 to 2026 seasons the link came out at 0.00 with no points, half a point and
# a full point for each reception, for both projection sources: measured on 2026-12-17.
# `sportstools backtest` measures the link and reports the setting that fits best, so a
# later run can update this figure.
SAME_GAME_LINK = 0.0

# Whether a player in a team defence's game is on its own team or on the team it faces.
OWN, FACING = "own", "facing"

# How far a team defence's score and another starter's in its game rise and fall together,
# by his team and position; the other team's defence faces it. A defence's miss runs against
# the offence it faces, most of all its quarterback and kicker, and with its own kicker.
# Measured on the 2013 to 2019 seasons under half a point a catch on 2026-12-26, with each
# team's likely starters: its best-projected quarterback, two backs, three receivers, tight
# end and kicker. Each is within about 0.03 of the figure over a bootstrap of the weeks.
# ROADMAP.md has the check on 2020 to 2026. A position not here counts `SAME_GAME_LINK`.
#
# An individual defender's score rises and falls with his own team's defence, which counts
# his sacks and takeaways too, and a little against the defence he faces. Measured the same
# way on 2026-12-26, with two of each defender's position a team, under the backtest's
# standard scoring, each within about 0.02 of the figure. With every player on offence or
# kicker, and with every other defender, in his game a defender's link was within 0.05 of
# none, so it counts `SAME_GAME_LINK`.
DEFENCE_LINKS: Mapping[tuple[str, str], float] = {
    (FACING, "QB"): -0.38,
    (FACING, "RB"): -0.16,
    (FACING, "WR"): -0.10,
    (FACING, "TE"): -0.10,
    (FACING, "K"): -0.31,
    (FACING, TEAM_DEFENCE): -0.21,
    (OWN, "QB"): -0.08,
    (OWN, "RB"): 0.05,
    (OWN, "WR"): -0.06,
    (OWN, "TE"): -0.07,
    (OWN, "K"): 0.19,
    (FACING, "DL"): -0.05,
    (FACING, "LB"): -0.03,
    (FACING, "DB"): -0.06,
    (OWN, "DL"): 0.21,
    (OWN, "LB"): 0.17,
    (OWN, "DB"): 0.16,
}


def same_game_link(
    first: tuple[str | None, str | None],
    second: tuple[str | None, str | None],
    players: float = SAME_GAME_LINK,
) -> float:
    """The link between the scores of two players in the same game, each given as his
    position and his team: `players` for two players, and one of `DEFENCE_LINKS` when one
    is a team defence."""
    (position, team), (other_position, other_team) = first, second
    if other_position == TEAM_DEFENCE and position != TEAM_DEFENCE:
        return same_game_link(second, first, players)
    if position != TEAM_DEFENCE:
        return players
    side = OWN if team is not None and team == other_team else FACING
    return DEFENCE_LINKS.get((side, other_position or ""), players)


def combined_spread(spread: float, other_spread: float, link: float = 0.0) -> float:
    """One standard deviation around the difference between two players' scores.

    `link` is the correlation between the two scores: 0 for two players in different
    games, and `SAME_GAME_LINK` for two in the same game.
    """
    if link == 0.0:
        return math.hypot(spread, other_spread)
    variance = spread * spread + other_spread * other_spread - 2.0 * link * spread * other_spread
    # Two equal spreads with a link of 1 leave nothing, and rounding can go just below it.
    return math.sqrt(max(variance, 0.0))


def chance_to_outscore(
    points: float, spread: float, other_points: float, other_spread: float, link: float = 0.0
) -> float:
    """The probability that the first player scores more than the second.

    `points` is each player's expected score, `spread` one standard deviation around it
    and `link` the correlation between the two scores.
    """
    combined = combined_spread(spread, other_spread, link)
    difference = points - other_points
    if combined == 0:
        # Neither projection has ever missed, so the higher one is certain to win.
        return EVEN if difference == 0 else float(difference > 0)
    return 0.5 * (1.0 + math.erf(difference / (combined * math.sqrt(2.0))))


def is_coin_flip(chance: float) -> bool:
    """Whether a probability is too close to 50% to call."""
    return abs(chance - EVEN) <= COIN_FLIP_MARGIN + 1e-9  # so that 55% itself counts
