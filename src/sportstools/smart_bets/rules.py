"""The stake limits of a smart bets list, taken from the bet log's bankroll rules.

The owner sets a budget, a maximum stake and a loss limit once. Where those rules stand
now depends on the bet log: results move the bankroll, and money on open bets is held
back. This turns that standing into the plain figures the stakes are held to, so the
list never suggests a stake beyond the rules. An owner with no rules can give a budget for
one run instead, and the open bets count on their games all the same.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from sportstools.bets.bankroll import BUDGET, Standing
from sportstools.bets.models import Bet
from sportstools.smart_bets.finder import StakeLimits

NO_BUDGET = "nothing is left of your budget"
LOSS_LIMIT_REACHED = "your loss limit is reached"
OPEN_BETS_AT_LIMIT = "your open bets could take you to your loss limit"


@dataclass(frozen=True)
class StakePlan:
    """How the stakes of one list are set."""

    # The limits the stakes are held to. None when no stake in dollars is given.
    limits: StakeLimits | None = None
    # Why the bankroll rules allow no stake now. None when they allow one, and when
    # there are no rules.
    withheld: str | None = None
    # Whether the limits come from the bankroll rules and the bet log.
    from_rules: bool = False
    # The open bets of the owner's own money that name no game at the odds provider,
    # because they were logged in the owner's words. No game's maximum stake counts them.
    unmatched: tuple[Bet, ...] = ()
    # The open parlays of the owner's own money that name a game but not one for every leg.
    # They count toward the games they name, and not toward those of their other legs.
    part_matched: tuple[Bet, ...] = ()


def plan_from_rules(
    standing: Standing, budget: float | None = None, max_stake: float | None = None
) -> StakePlan:
    """The stake limits the bankroll rules allow now.

    `budget` and `max_stake` are the owner's figures for one run. They can lower what the
    rules allow and never raise it.
    """
    bankroll = standing.available if budget is None else min(standing.available, budget)
    # A smaller bankroll does not lower the maximum stake. Open bets are out of the bankroll
    # already, so their money would come off their game's room twice.
    most = standing.rules.max_stake
    if max_stake is not None:
        most = min(most, max_stake)
    # The bankroll and the loss limit hold the stakes of the whole list, and so each of them.
    if min(bankroll, most, standing.loss_room) <= 0.0:
        return StakePlan(withheld=why_no_stake(standing), from_rules=True)
    limits = StakeLimits(bankroll, most, standing.loss_room)
    return _with_open_bets(limits, standing.open_bets, from_rules=True)


def plan_for_budget(budget: float, max_stake: float | None, bets: Iterable[Bet]) -> StakePlan:
    """The stake limits of a budget given for one run, when there are no bankroll rules.

    The open bets among `bets`, those in the log, count toward the maximum stake on their
    games as they do with rules. Their money is not taken off the budget, which is what the
    owner says he has now, and there is no loss limit.
    """
    open_bets = [bet for bet in bets if bet.is_open]
    return _with_open_bets(StakeLimits.for_budget(budget, max_stake), open_bets, from_rules=False)


def _with_open_bets(
    limits: StakeLimits, open_bets: Sequence[Bet], *, from_rules: bool
) -> StakePlan:
    """The plan that holds the stakes to `limits`, with the owner's own money on his open bets
    counted on their games. The bets that no game counts are kept apart, and so are those that
    not each of their games does."""
    unmatched, part_matched = [], []
    for bet in open_bets:
        if bet.cash_staked <= 0.0:
            continue
        if not games_of(bet):
            unmatched.append(bet)
        elif bet.is_parlay and len(bet.legs) != bet.leg_count:
            part_matched.append(bet)
    return StakePlan(
        replace(limits, on_games=money_on_games(open_bets)),
        from_rules=from_rules,
        unmatched=tuple(unmatched),
        part_matched=tuple(part_matched),
    )


def money_on_games(bets: Iterable[Bet]) -> dict[str, float]:
    """The owner's own money on each game the bets are on, by the odds provider's id.

    A bonus bet puts none of it on its game, so it takes no room there.
    """
    on_games: dict[str, float] = {}
    for bet in bets:
        if bet.cash_staked <= 0.0:
            continue
        for game in games_of(bet):
            on_games[game] = on_games.get(game, 0.0) + bet.cash_staked
    return on_games


def games_of(bet: Bet) -> frozenset[str]:
    """The games a bet is on, by the odds provider's id: its own, and those of a parlay's
    matched legs. Each is there once, however many legs are on it.

    A parlay's stake counts whole on each of them, as the exposure view counts it, since
    losing any one leg loses it all.
    """
    games = (bet.event_id, *(leg.event_id for leg in bet.legs))
    return frozenset(game for game in games if game is not None)


def why_no_stake(standing: Standing) -> str:
    """Which rule leaves nothing for a new bet, in words for the report."""
    if standing.cap(standing.rules.max_stake).limited_by == BUDGET:
        return NO_BUDGET
    if standing.period_loss >= standing.rules.loss_limit:
        return LOSS_LIMIT_REACHED
    return OPEN_BETS_AT_LIMIT
