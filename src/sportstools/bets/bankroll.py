"""The bankroll rules: a budget, a maximum stake and a loss limit, set once by the owner.

The smart bets never suggest a stake beyond them, and the promotions report marks a stake
or a hedge that is over them. Anything that sizes a stake asks here first:

    rules = load_rules(settings.bankroll_file)
    now_standing = standing(rules, read_log(settings.bets_file, missing_ok=True), now)
    stake = now_standing.cap(wanted).amount

`Standing.available` is the bankroll a staking plan, such as a fraction of Kelly, should
be worked out from, and `Standing.cap` cuts any stake down to what the rules allow.

The rules are the owner's own figures, so `bankroll.toml` is ignored by git, and
`bankroll.example.toml` shows the settings. Without the file there are no rules:
`find_rules` gives None, and `plan_from_rules` in `smart_bets/rules.py`, which joins the
rules to the smart bets list, is not used.
"""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from sportstools.bets.models import Bet, BetsError, Moment, to_cents, whole_cents
from sportstools.promos.models import PENNSYLVANIA

# Where the rules send anyone for whom betting has stopped being fun. The page is the
# Pennsylvania Gaming Control Board's, and the number spells 1-800-GAMBLER.
HELPLINE = (
    "If gambling is a problem for you or someone you know, call 1-800-GAMBLER "
    "(1-800-426-2537), or see https://responsibleplay.pa.gov/get-gambling-addiction-help/"
)

Period = Literal["week", "month", "year"]

# A week runs from Tuesday to Monday, so that one NFL week, Thursday to Monday night,
# falls inside it.
WEEK_STARTS = 1  # Tuesday, counting Monday as 0

MAX_STAKE = "the maximum stake"
BUDGET = "the budget"
LOSS_LIMIT = "the loss limit"

# A limit. A stake is in whole cents, so a part of a cent in a limit allows nothing more.
Dollars = Annotated[float, Field(allow_inf_nan=False), AfterValidator(whole_cents), Field(gt=0)]


class BankrollError(BetsError):
    """The bankroll rules are missing, or something in them cannot be used."""


class BankrollRules(BaseModel):
    """The owner's limits. Every amount is in dollars."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # The money set aside for betting. Winnings add to it and losses take from it.
    budget: Dollars
    # The most to put on any one bet.
    max_stake: Dollars
    # The most to lose in one period. Once it is lost, no stake is suggested until the
    # next period starts.
    loss_limit: Dollars
    loss_period: Period = "month"
    # When the budget was set. Bets placed before it are left out of the sums. Without
    # it, every bet in the log counts.
    since: Moment | None = None

    @model_validator(mode="after")
    def _within_budget(self) -> Self:
        if self.max_stake > self.budget:
            raise ValueError("max_stake is more than the budget")
        if self.loss_limit > self.budget:
            raise ValueError("loss_limit is more than the budget")
        return self


@dataclass(frozen=True)
class StakeCap:
    """A stake after the rules, and the rule that cut it down, if one did."""

    amount: float
    limited_by: str | None = None


@dataclass(frozen=True)
class Standing:
    """Where the bankroll stands under the rules at one moment.

    What a limit leaves is worked out to the cent. Dollars do not subtract exactly as floats:
    $10 less $1.12 comes to a hair under $8.88, and a stake of $8.88 would be over it.
    """

    rules: BankrollRules
    # What the settled bets have won or lost since the budget was set, rounded down to the
    # cent (`standing`).
    settled_profit: float
    # The owner's own money on bets that are still open.
    at_risk: float
    # When the current loss period began, and the net loss in it, rounded up to the cent. A
    # period in profit has a loss of zero.
    period_start: datetime
    period_loss: float
    # The bets still open that the sums count, in the order of the log.
    open_bets: tuple[Bet, ...] = ()

    @property
    def available(self) -> float:
        """The bankroll now: the budget, plus results, less the money on open bets."""
        return max(whole_cents(self.rules.budget + self.settled_profit - self.at_risk), 0.0)

    @property
    def loss_room(self) -> float:
        """What can still be lost this period. The money on open bets counts as lost."""
        return max(whole_cents(self.rules.loss_limit - self.period_loss - self.at_risk), 0.0)

    @property
    def max_stake(self) -> float:
        """The most the rules allow on a new bet now."""
        return self.cap(self.rules.max_stake).amount

    def cap(self, stake: float) -> StakeCap:
        """Cut a stake down to what the rules allow, and name the rule that binds.

        The result is never more than `stake`, which counts to the cent as the log writes
        it, and it is zero when the budget is spent or the loss limit is reached.
        """
        stake = to_cents(stake)
        limits = (
            (self.rules.max_stake, MAX_STAKE),
            (self.available, BUDGET),
            (self.loss_room, LOSS_LIMIT),
        )
        limit, rule = min(limits, key=lambda item: item[0])
        if stake <= limit:
            return StakeCap(max(stake, 0.0))
        return StakeCap(limit, rule)


def parse_rules(text: str) -> BankrollRules:
    """The rules in the text of a bankroll file."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise BankrollError(f"the bankroll file is not valid TOML: {error}") from None
    try:
        return BankrollRules.model_validate(data)
    except ValidationError as error:
        lines = []
        for issue in error.errors():
            setting = ".".join(str(part) for part in issue["loc"])
            message = issue["msg"].removeprefix("Value error, ")
            lines.append(f"{setting + ': ' if setting else ''}{message}")
        raise BankrollError("the bankroll file has problems:\n  " + "\n  ".join(lines)) from None


def load_rules(path: Path) -> BankrollRules:
    """The rules in a file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BankrollError(
            f"there are no bankroll rules at {path}. Copy bankroll.example.toml to "
            "bankroll.toml and set your own budget, maximum stake and loss limit."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise BankrollError(
            f"the bankroll file at {path} could not be read ({type(error).__name__})"
        ) from None
    return parse_rules(text)


def find_rules(path: Path) -> BankrollRules | None:
    """The rules in a file, or None when the owner has not set any there."""
    return load_rules(path) if path.exists() else None


def period_start(now: datetime, period: Period) -> datetime:
    """When the loss period that holds `now` began, in Eastern time."""
    today = now.astimezone(PENNSYLVANIA).date()
    if period == "week":
        first = today - timedelta(days=(today.weekday() - WEEK_STARTS) % 7)
    elif period == "month":
        first = today.replace(day=1)
    else:
        first = date(today.year, 1, 1)
    return datetime(first.year, first.month, first.day, tzinfo=PENNSYLVANIA)


def standing(rules: BankrollRules, bets: Iterable[Bet], now: datetime) -> Standing:
    """Where the bankroll stands now, from the rules and the bets in the log."""
    start = period_start(now, rules.loss_period)
    settled_profit = at_risk = period_profit = 0.0
    still_open: list[Bet] = []
    for bet in bets:
        if rules.since is not None and bet.placed < rules.since:
            continue
        profit = bet.profit
        if profit is None:
            at_risk += bet.cash_staked
            still_open.append(bet)
            continue
        settled_profit += profit
        if bet.counted_on >= start:
            period_profit += profit
    # A win without a payout in the log counts at its odds, which seldom come to whole cents,
    # and the log does not say which way the book rounded it. So each sum is rounded down, a
    # profit to less and a loss to more: a stake is never allowed on a cent that may not be
    # there. It is done once and here, so that the figures the bankroll page shows add up.
    settled_profit, period_profit = whole_cents(settled_profit), whole_cents(period_profit)
    period_loss = -period_profit if period_profit < 0.0 else 0.0
    return Standing(rules, settled_profit, at_risk, start, period_loss, tuple(still_open))
