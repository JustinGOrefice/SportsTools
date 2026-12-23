"""A trade's worth to both teams in it, as text for the terminal.

The web service takes its words from here too, so the trade page says what the terminal
says. Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.lineup.confidence import COIN_FLIP_MARGIN
from sportstools.lineup.report import describe, percent, team_title
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.trades.analysis import (
    LATER_MARGIN,
    Drop,
    Side,
    TradeAnalysis,
    Traded,
    TradeWeek,
    Verdict,
)
from sportstools.waivers.report import KEEPER_TYPES, weeks_label
from sportstools.waivers.report import verdict as pickup_verdict

NAME_WIDTH = 40

# The coin-flip range around 50%, in percentage points, as the notes give it.
_MARGIN_POINTS = f"{COIN_FLIP_MARGIN * 100:.0f} percentage points"

_HOW = (
    "A trade's points are the expected points it adds to a team's best lineup over the weeks "
    "shown, each week's lineup set as the start/sit engine would set it, against the team as "
    "it is now. A team left with more players than its roster holds drops the one whose loss "
    "costs least, and a roster spot the trade frees goes to the best waiver target for it, "
    "who may have to be claimed on waivers first.",
    "The percentage is the probability that the trade adds points to a team's lineups. "
    f"Within {_MARGIN_POINTS} of 50% it is too close to call.",
    "Value is a player's expected points over the weeks shown above a replacement player's, "
    "as `sportstools values` gives it: what he is worth to any team in the league, whatever "
    "its roster. The trade's points are what the players are worth to these two teams.",
    "A player on a reserve or taxi list counts in no lineup. One who changes hands goes on the "
    "same list at his new team if it has room there, and on its bench if not.",
    "Only players can be named. Draft picks have no value here yet, and waiver budget that "
    "changes hands is not counted.",
)


def _notes(places: Places) -> tuple[str, ...]:
    """The notes, with the backtest named as `places` names it: a command, or a page."""
    return (
        *_HOW,
        f"These figures are estimates. {capital(places.backtest)} checks the projections "
        "behind them against past seasons, but not the trade percentages.",
    )


# The notes as the command line prints them.
NOTES = _notes(COMMANDS)

# The title of the table of the players' values.
VALUE_TITLE = "Value above a replacement player"

KEEPER_NOTE = (
    "This is a keeper league. The values only cover this season, so a player a team can keep "
    "can be worth more than he shows."
)


def dynasty_note(cap: int | None) -> str:
    """How a dynasty league's trade counts the seasons after this one."""
    note = (
        "This is a dynasty league, so the trade also counts what the players are worth after "
        "this season, from `sportstools values`: those got and picked up, less those given "
        "and dropped. A trade that does not clearly add points this season is worth making "
        f"when it adds at least {LATER_MARGIN:.0f} points this season and after it together, "
        "a point a game over a 17-game season."
    )
    if cap is None:
        return note
    seasons = "season" if cap == 1 else "seasons"
    return f"{note} The later values count up to {cap} {seasons} after this one."


@dataclass(frozen=True)
class TradeReport:
    entry: LeagueLineup
    # The week asked about, which the trade counts from unless a player in it has played.
    week: int
    analysis: TradeAnalysis
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def _names(players: Sequence[Traded]) -> str:
    named = [describe(player.outlook) for player in players]
    if len(named) == 1:
        return named[0]
    return f"{', '.join(named[:-1])} and {named[-1]}"


def _counted(analysis: TradeAnalysis) -> str:
    """Which weeks the trade counts over, and why this week is left out when it is."""
    if analysis.played is None:
        return f"counted over {weeks_label(analysis.weeks)}"
    if not analysis.weeks:
        return (
            "with no week of this season left to count: a player in it has played in week "
            f"{analysis.played}, the last one"
        )
    return (
        f"counted over {weeks_label(analysis.weeks)}, because a player in it has played in "
        f"week {analysis.played}"
    )


def verdict_line(side: Side, *, counts_later: bool) -> str:
    """Whether the trade is worth making for the owner, and why."""
    margin = f"{LATER_MARGIN:.0f}"
    if side.verdict is Verdict.MAKE:
        if not (side.clear and side.gain > 0):
            return (
                f"Worth making for the seasons after this one: it adds at least {margin} "
                "points this season and after it together."
            )
        found = "Worth making: it clearly adds points to your lineups"
        return f"{found}, more than it costs after this season." if side.later < 0 else f"{found}."
    if side.verdict is Verdict.DECLINE:
        if not (side.clear and side.gain < 0):
            return (
                f"Not worth making: it costs at least {margin} points this season and after "
                "it together."
            )
        found = "Not worth making: it clearly costs your lineups points"
        return f"{found}, more than it adds after this season." if side.later > 0 else f"{found}."
    return f"Too close to call: {_why_close(side, counts_later=counts_later)}."


def _why_close(side: Side, *, counts_later: bool) -> str:
    margin = f"{LATER_MARGIN:.0f}"
    if not side.weeks:
        if counts_later:
            return f"no week of this season is left, and it adds less than {margin} after it"
        return "no week of this season is left to count it in"
    if side.gain == 0 and all(not week.joins and not week.leaves for week in side.weeks):
        return "it changes none of your best lineups"
    if side.clear and side.gain > 0:
        return "it adds points this season, but costs as many or more after it"
    if side.clear and side.gain < 0:
        return (
            "it costs points this season, and what it adds after this season makes up for "
            f"them by less than {margin}"
        )
    return f"the probability that it adds points to your lineups is within {_MARGIN_POINTS} of 50%"


def _theirs(side: Side) -> str:
    if side.verdict is Verdict.MAKE:
        return "By these projections it helps them."
    if side.verdict is Verdict.DECLINE:
        return "By these projections it costs them."
    return "For them it is too close to call."


def _figures(side: Side, *, counts_later: bool) -> str:
    found = (
        f"{side.gain:+.1f} points, {percent(side.chance)} to add points"
        if side.weeks
        else "nothing this season"
    )
    return f"{found}; {side.later:+.1f} after this season" if counts_later else found


def _listed(players: Sequence[PlayerOutlook]) -> str:
    return ", ".join(describe(player) for player in players)


def _week_line(week: TradeWeek, whose: str) -> str:
    if not week.joins and not week.leaves:
        return f"Week {week.week}: no change to {whose} lineup."
    parts = [f"Week {week.week}: {week.gain:+.1f}."]
    if week.joins:
        parts.append(f"In: {_listed(week.joins)}.")
    if week.leaves:
        parts.append(f"Out: {_listed(week.leaves)}.")
    return " ".join(parts)


def _drop_line(drop: Drop, *, yours: bool, counts_later: bool) -> str:
    who, whose = ("Drop", "your") if yours else ("They drop", "their")
    cost = "nothing" if drop.cost == 0 else f"{drop.cost:.1f} points"
    if counts_later:
        cost += f" over these weeks and {drop.later:.1f} after this season"
        least = "nobody costs less this season and after it together"
    else:
        cost += " over these weeks"
        least = "nobody costs less"
    return (
        f"{who} {describe(drop.outlook)} to make room. Losing him costs {whose} lineups "
        f"{cost}, which the figures count; {least}."
    )


def lead_lines(report: TradeReport) -> list[str]:
    """Who the trade is with and over which weeks, and who changes hands. Whether it is
    worth making comes after, in `verdict_line`."""
    analysis = report.analysis
    return [
        f"A trade with {analysis.theirs.team_name}, {_counted(analysis)}.",
        f"You give {_names(analysis.yours.gives)}.",
        f"You get {_names(analysis.yours.gets)}.",
    ]


def side_heading(side: Side, *, yours: bool, counts_later: bool) -> str:
    """What the trade does for one team, in figures, and for the other team whether it
    helps them."""
    figures = _figures(side, counts_later=counts_later)
    if yours:
        return f"For you: {figures}."
    return f"For {side.team_name}: {figures}. {_theirs(side)}"


def side_lines(side: Side, *, yours: bool, counts_later: bool) -> list[str]:
    """Each week's change to a team's lineup, and the drops and pickups the trade makes."""
    lines = [_week_line(week, "your" if yours else "their") for week in side.weeks]
    lines += [_drop_line(drop, yours=yours, counts_later=counts_later) for drop in side.drops]
    if side.undropped:
        count = f"{side.undropped} more player{'' if side.undropped == 1 else 's'}"
        lines.append(
            f"To fit the roster {'you' if yours else 'they'} would drop {count}, and nobody "
            "else on the team can be judged: each has no projection, is ruled out by injury "
            "or has played this week. The figures count no such drop."
        )
    for target in side.adds:
        who = "Pick up" if yours else "They can pick up"
        lines.append(
            f"{who} {describe(target.player)}, a free agent, for the roster spot the trade "
            f"frees: {pickup_verdict(target)}."
        )
    lines += _freed_lines(side, yours=yours)
    return lines


def _freed_lines(side: Side, *, yours: bool) -> list[str]:
    """What becomes of the roster spots the trade frees and no pickup fills."""
    left = side.freed - len(side.adds)
    if left <= 0:
        return []
    spots = "a roster spot" if left == 1 else f"{left} roster spots"
    if side.open_before == 0:
        return [f"The trade frees {spots} that no free agent is worth picking up for."]
    who = "You have" if yours else "They have"
    return [
        f"The trade frees {spots}. {who} {side.open_before} open already, so no pickup is "
        "counted for it: one worth making is worth making without the trade."
    ]


def _value_cells(label: str, player: Traded, *, counts_later: bool) -> list[str]:
    value = player.value
    cells = [label, describe(player.outlook), "-" if value is None else f"{value.value:+.1f}"]
    if counts_later:
        later = "-" if value is None or value.later is None else f"{value.later:+.1f}"
        cells += [later, "-" if value is None else f"{value.total:+.1f}"]
    return cells


def value_table(side: Side, *, counts_later: bool) -> tuple[list[str], list[list[str]]]:
    """The players' values as a table: its header, and a row for each player given and got,
    with "-" for a value there is none of."""
    header = ["", "Player", "Value", *(("Later", "Total") if counts_later else ())]
    rows = [_value_cells("Give", player, counts_later=counts_later) for player in side.gives]
    rows += [_value_cells("Get", player, counts_later=counts_later) for player in side.gets]
    return header, rows


def _worth(players: Sequence[Traded]) -> float:
    return sum(player.value.total for player in players if player.value is not None)


def value_summary(side: Side) -> list[str]:
    """What the players given and got are worth in all, and which have no value."""
    given, got = _worth(side.gives), _worth(side.gets)
    difference = got - given
    lines = [f"In all you give {given:+.1f} and get {got:+.1f}, a difference of {difference:+.1f}."]
    unvalued = [player for player in (*side.gives, *side.gets) if player.value is None]
    if unvalued:
        lines.append(f"Not valued: {_names(unvalued)}, with no projection or no slot to start in.")
    return lines


def _value_lines(side: Side, *, counts_later: bool) -> list[str]:
    title = f"  {VALUE_TITLE:<{NAME_WIDTH + 9}}{'Value':>8}"
    if counts_later:
        title += f"{'Later':>9}{'Total':>9}"
    lines = [title]
    _, rows = value_table(side, counts_later=counts_later)
    for label, name, value, *later in rows:
        # Wide enough for a later value of a thousand points or more.
        after = "".join(f"{cell:>9}" for cell in later)
        lines.append(f"    {label:<7}{name:<{NAME_WIDTH}}{value:>8}{after}")
    lines += [f"    {line}" for line in value_summary(side)]
    return lines


def render_team(report: TradeReport) -> str:
    """The trade for the owner's team and for the other team, and the players' values."""
    analysis = report.analysis
    yours, theirs, later = analysis.yours, analysis.theirs, analysis.counts_later
    lines = [
        team_title(report.entry, report.week),
        *(f"  {line}" for line in lead_lines(report)),
        f"  {verdict_line(yours, counts_later=later)}",
        "",
        f"  {side_heading(yours, yours=True, counts_later=later)}",
    ]
    lines += [f"    - {line}" for line in side_lines(yours, yours=True, counts_later=later)]
    lines.append(f"  {side_heading(theirs, yours=False, counts_later=later)}")
    lines += [f"    - {line}" for line in side_lines(theirs, yours=False, counts_later=later)]
    lines += ["", *_value_lines(yours, counts_later=later)]
    return "\n".join(lines)


def notes_for(report: TradeReport, places: Places) -> list[str]:
    """The notes, with how the league counts the seasons after this one, and the backtest
    named as `places` names it."""
    notes = list(_notes(places))
    if report.analysis.counts_later:
        notes.insert(3, dynasty_note(report.analysis.later_cap))
    elif report.entry.league.settings.type in KEEPER_TYPES:
        notes.insert(3, KEEPER_NOTE)
    return [*notes, *report.season_notes]


def render_text(report: TradeReport) -> str:
    notes = "\n".join((*notes_for(report, COMMANDS), ATTRIBUTION))
    return f"{render_team(report)}\n\n{notes}"
