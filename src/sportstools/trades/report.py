"""A trade's worth to both teams in it, as text for the terminal.

The web service takes its words from here too, so the trade page says what the terminal
says. Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.lineup.confidence import COIN_FLIP_MARGIN
from sportstools.lineup.guillotine import BEST_BALL_LATER
from sportstools.lineup.playoffs import Out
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
from sportstools.values.pick_report import TRADE_NOTES, range_lines
from sportstools.values.picks import PickValue
from sportstools.values.report import (
    BACK_NOTE,
    DRAFTED_NOTE,
    UNSIGNED_NOTE,
    estimates_note,
    named,
    seasons_label,
    valued_name,
    why_unvalued,
)
from sportstools.values.worth import Ended
from sportstools.waivers.cover import chances_label
from sportstools.waivers.report import (
    KEEPER_TYPES,
    chance_range,
    later_chances,
    no_game_in,
    rests_on_later_cuts,
    unread_line,
    weeks_label,
)
from sportstools.waivers.report import verdict as pickup_verdict
from sportstools.waivers.targets import MARGIN_BASIS, SHOWN_COVER, still_in

NAME_WIDTH = 40

# The coin-flip range around 50%, in percentage points, as the notes give it.
_MARGIN_POINTS = f"{COIN_FLIP_MARGIN * 100:.0f} percentage points"

# What a trade leaves out. The last of the notes on how one is worked out.
_LEFT_OUT = (
    "Rookie picks count only in a dynasty league, and waiver budget that changes hands is not "
    "counted."
)

# How a player's worth as cover for an injury is counted, with the chances and the counting
# `sportstools waivers` uses.
_COVER = (
    "In each week after this one, a quarterback, running back, receiver, tight end or "
    "individual defender in a team's lineup misses his game about 1 time in 18 a week ahead "
    "and about 1 in 4 three months ahead, and a kicker about 1 in 70 and 1 in 8, whatever the "
    "reason, as measured on past seasons. The bench fills in for him, and a trade's points "
    "count what each team's lineups are then expected to lose, as `sportstools waivers` "
    "counts it. So sending away a team's only backup at a position costs points, and a drop "
    "who would fill in costs his worth as cover. Players missing the same week are counted "
    "together, however many there are, or two at a time in a league whose flex slots overlap. "
    "A team defense always plays, so it never counts as cover."
)

# What of this week a value counts once its games are on, and for a player who misses it.
_THIS_WEEK = (
    "This week counts in a player's value until his game kicks off, and not after. One who is "
    "ruled out is set against the replacement player only from the first week he may play."
)

_VALUE = (
    "Value is a player's expected points over the weeks shown above a replacement player's, "
    "as `sportstools values` gives it: what he is worth to any team in the league, whatever "
    "its roster. The trade's points are what the players are worth to these two teams. "
    f"{_THIS_WEEK}"
)

# The same in a league that cuts a team each week, where `values` counts each week after the
# next cut's at your team's chance to still be in then, so a value is what a player is worth
# to you.
_VALUE_TO_YOU = (
    "Value is a player's expected points over the weeks shown above a replacement player's, "
    "as `sportstools values` gives it: what he is worth to your team, whatever its roster, "
    "with each week after the next cut's at your team's chance to still be in then. The "
    "trade's points are what the players are worth to these two teams, each at its own chance. "
    f"{_THIS_WEEK}"
)

# The same where a week left counts nothing for your team, such as one of its bye.
_VALUE_IN_YOUR_WEEKS = (
    "Value is a player's expected points over the weeks that count for your team above a "
    "replacement player's, as `sportstools values` gives it: what he is worth to your team, "
    "whatever its roster. The trade's points are what the players are worth to these two teams, "
    "each over the weeks that count for it."
)

_HOW = (
    "A trade's points are the expected points it adds to a team's best lineup over the weeks "
    "shown, each week's lineup set as the start/sit engine would set it, against the team as "
    "it is now, less what it is expected to lose when a starter misses a game. A team left with "
    "more players than its roster holds drops the one whose loss costs least, and a roster "
    "spot the trade frees goes to the best waiver target for it, who may have to be claimed "
    "on waivers first.",
    "The percentage is the probability that the trade adds points to a team's lineups. "
    f"Within {_MARGIN_POINTS} of 50% it is too close to call.",
    _COVER,
    _VALUE,
    "A player on a reserve or taxi list counts in no lineup, but for one on injured reserve who "
    "may be back, from the week he may play, and one on a reserve list who is fit, or listed Out "
    "or Doubtful, in full from the next week. One who changes hands goes on the same list at his "
    "new team if it has room there, and on its bench if not.",
    _LEFT_OUT,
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
        "This is a dynasty league, so the trade also counts what the players and any rookie "
        "picks are worth after this season, from `sportstools values`: those got and picked up, "
        "less those given and dropped. A trade that does not clearly add points this season is "
        f"worth making when it adds at least {LATER_MARGIN:.0f} points this season and after it "
        f"together, {MARGIN_BASIS}."
    )
    if cap is None:
        return note
    seasons = "season" if cap == 1 else "seasons"
    return f"{note} The later values count up to {cap} {seasons} after this one."


def no_verdict(out: Out) -> str:
    """Why a trade is not looked at for a team with no week left that counts, outside a dynasty
    league."""
    return (
        f"Your team {out}, so what a trade adds this season is not counted, and it gets no verdict."
    )


def ended_line(ended: Ended) -> str:
    """What the page says over the players to pick from once only the seasons to come count."""
    if ended.out is not None:
        return _later_line("Your team", ended, ended.out, None, "you")
    return (
        f"This league's {ended.season} season is over, so a trade counts "
        f"{seasons_label(ended.season, None)}."
    )


def _later_line(who: str, ended: Ended, out: Out, cap: int | None, whom: str) -> str:
    """That a dynasty team with no week left that counts gets only the seasons to come."""
    seasons = seasons_label(ended.season, cap)
    return f"{who} {out}, so only what a trade adds in {seasons} counts for {whom}."


def ended_note(ended: Ended, cap: int | None) -> str:
    """How a dynasty league's trade is worked out once only the seasons to come count, for the
    league or for a team with no week left that counts."""
    if ended.out is not None:
        return (
            f"For a team in a dynasty league that {ended.out}, a trade's points are what the "
            f"players and any rookie picks are worth in {seasons_label(ended.season, cap)}, from "
            "`sportstools values`: those got, less those given and dropped. Nothing of its "
            "lineup is in them. A trade is worth making for it when it adds at least "
            f"{LATER_MARGIN:.0f} points, {MARGIN_BASIS}. If it is left with more players than its "
            "roster holds it drops the one worth least then, never one whose game this week has "
            "started, and a roster spot the trade frees counts for nothing."
        )
    return (
        f"This is a dynasty league whose {ended.season} season is over, so a trade's points are "
        f"what the players and any rookie picks are worth in {seasons_label(ended.season, cap)}, "
        "from `sportstools values`: those got, less those given and dropped. Nothing of either "
        "team's lineup is in them. A trade is worth making when it adds at least "
        f"{LATER_MARGIN:.0f} points, {MARGIN_BASIS}. A team left with more players than its "
        "roster holds drops the one worth least, and a roster spot the trade frees counts for "
        "nothing."
    )


@dataclass(frozen=True)
class TradeReport:
    entry: LeagueLineup
    # The week asked about, which the trade counts from unless a player in it has played.
    # None once the regular season is over.
    week: int | None
    analysis: TradeAnalysis
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def _names(players: Sequence[Traded], picks: Sequence[PickValue] = ()) -> str:
    names = [named(player.outlook) for player in players]
    names += [f"the {value.pick.described}" for value in picks]
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _counted(analysis: TradeAnalysis) -> str:
    """Which weeks the trade counts over, and why this week is left out when it is, or which
    seasons once no week counts."""
    if analysis.ended is not None:
        return f"counted over {seasons_label(analysis.ended.season, analysis.later_cap)}"
    if not analysis.weeks:
        return (
            "with no week of this season left to count: a player in it has played in week "
            f"{analysis.played}, the last one"
        )
    idle = (*analysis.yours.idle, *analysis.theirs.idle)
    counted = f"counted over {weeks_label(analysis.weeks, idle)}"
    if analysis.played is None:
        return counted
    return f"{counted}, because a player in it has played in week {analysis.played}"


def verdict_line(analysis: TradeAnalysis) -> str:
    """Whether the trade is worth making for the owner, and why."""
    side = analysis.yours
    margin = f"{LATER_MARGIN:.0f}"
    if side.ended is not None:
        return _ended_verdict(side.verdict, side.ended, analysis.later_cap)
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
    return f"Too close to call: {_why_close(side, counts_later=analysis.counts_later)}."


def _ended_verdict(verdict: Verdict, ended: Ended, cap: int | None) -> str:
    """The verdict on a trade that only the seasons after this one count in."""
    seasons, margin = seasons_label(ended.season, cap), f"{LATER_MARGIN:.0f}"
    if verdict is Verdict.MAKE:
        return f"Worth making: it adds at least {margin} points over {seasons}."
    if verdict is Verdict.DECLINE:
        return f"Not worth making: it costs at least {margin} points over {seasons}."
    return f"Too close to call: it adds or costs less than {margin} points over {seasons}."


def _why_close(side: Side, *, counts_later: bool) -> str:
    margin = f"{LATER_MARGIN:.0f}"
    if not side.weeks:
        if counts_later:
            return f"no week of this season is left, and it adds less than {margin} after it"
        return "no week of this season is left to count it in"
    if side.gain == 0 and all(not week.joins and not week.leaves for week in side.weeks):
        counted = " in the weeks that count for you" if side.idle else ""
        later = f", and adds or costs less than {margin} points after this season"
        return f"it changes none of your best lineups{counted}{later if side.picks else ''}"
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


def _figures(side: Side, analysis: TradeAnalysis) -> str:
    if side.ended is not None:
        when = "" if side.ended.out is None else " after this season"
        return f"{side.later:+.1f} points{when}"
    found = (
        f"{side.gain:+.1f} points, {percent(side.chance)} to add points"
        if side.weeks
        else "nothing this season"
    )
    return f"{found}; {side.later:+.1f} after this season" if analysis.counts_later else found


def _listed(players: Sequence[PlayerOutlook]) -> str:
    return ", ".join(named(player) for player in players)


def _week_line(week: TradeWeek, whose: str) -> str:
    if not week.joins and not week.leaves:
        return f"Week {week.week}: no change to {whose} lineup."
    parts = [f"Week {week.week}: {week.gain:+.1f}."]
    if week.joins:
        parts.append(f"In: {_listed(week.joins)}.")
    if week.leaves:
        parts.append(f"Out: {_listed(week.leaves)}.")
    counted = still_in(week.weight, week.gain, week.counted_gain, f"{whose} team is")
    return " ".join(parts) + counted


def _cover_line(cover: float, analysis: TradeAnalysis, *, yours: bool) -> str:
    """What the trade changes in what a team's lineups are expected to lose when a starter
    misses a game."""
    whose = "your" if yours else "their"
    more = "less" if cover > 0 else "more"
    counted = _side(analysis, yours=yours).weeks
    weeks = [week.week for week in counted]
    this_week = analysis.this_week if analysis.this_week is not None else weeks[0]
    label = chances_label(this_week, weeks)
    # In a league that cuts a team each week, a later week's cover counts at its weight.
    still = f" Each week counts at the chance {whose} team is still in then."
    weighted = still if any(week.weight < 1 for week in counted) else ""
    return (
        f"Cover for injuries ({cover:+.1f}): after the trade {whose} lineups are expected to "
        f"lose {abs(cover):.1f} points {more} over these weeks to starters who miss a game "
        f"after this week, at the chance that one does: {label}.{weighted} The figures count it."
    )


def _drop_line(drop: Drop, analysis: TradeAnalysis, *, yours: bool) -> str:
    who, whose = ("Drop", "your") if yours else ("They drop", "their")
    if _side(analysis, yours=yours).ended is not None:
        cost = "nothing" if drop.later == 0 else f"{drop.later:.1f} points"
        return (
            f"{who} {named(drop.outlook)} to make room. Losing him costs {cost}, which the "
            "figures count; nobody costs less."
        )
    cost = "nothing" if drop.cost == 0 else f"{drop.cost:.1f} points"
    if analysis.counts_later:
        cost += f" over these weeks and {drop.later:.1f} after this season"
        least = "nobody costs less this season and after it together"
    else:
        cost += " over these weeks"
        least = "nobody costs less"
    return (
        f"{who} {named(drop.outlook)} to make room. Losing him costs {whose} lineups "
        f"{cost}, which the figures count; {least}."
    )


def weights_line(analysis: TradeAnalysis, *, best_ball: bool = False) -> str | None:
    """How the weeks after the next cut's count for each team, in a league that cuts a team
    each week, then in a `best_ball` league what the chances rest on, where a week turns on a
    cut after the next one for either team. Where Sleeper did not give the matchups the chances
    rest on, that each of them counts in full. None where no week after it is counted, and in any
    other league."""
    if analysis.weights is None:
        return unread_line(analysis.unread_week)
    mine, theirs = analysis.weights
    yours = later_chances(mine, analysis.weeks)
    found = later_chances(theirs, analysis.weeks)
    if yours is None or found is None:
        return None
    first, later = yours
    other = chance_range(found[1], weeks=False)
    line = (
        f"Each week after week {first} counts at each team's chance to still be in then: yours "
        f"{chance_range(later)}, {analysis.theirs.team_name}'s {other}. A trade's own effect "
        "on either team's chance to survive is not counted."
    )
    weeks = analysis.weeks
    turns = best_ball and (rests_on_later_cuts(mine, weeks) or rests_on_later_cuts(theirs, weeks))
    return f"{line} {BEST_BALL_LATER}" if turns else line


def _uncounted(analysis: TradeAnalysis, *, yours: bool) -> str | None:
    """Which of the weeks left count nothing for one team while its league's season goes on,
    and why: some, as in a bye in the league's playoffs, or every one. None where all count."""
    side = _side(analysis, yours=yours)
    who, whom = ("Your team", "you") if yours else (side.team_name, "them")
    if side.ended is not None and side.ended.out is not None:
        if analysis.counts_later:
            return _later_line(who, side.ended, side.ended.out, analysis.later_cap, whom)
        return f"{who} {side.ended.out}, so nothing a trade does counts for {whom}."
    if side.idle:
        return (
            f"{who} has {no_game_in(side.idle)}, so nothing the trade does then counts for {whom}."
        )
    return None


def lead_lines(report: TradeReport) -> list[str]:
    """Who the trade is with and over which weeks, who changes hands, which weeks count nothing
    for a team, and in a league that cuts a team each week how its later weeks count. Whether
    it is worth making comes after, in `verdict_line`."""
    analysis = report.analysis
    lines = (
        f"A trade with {analysis.theirs.team_name}, {_counted(analysis)}.",
        f"You give {_names(analysis.yours.gives, analysis.yours.gives_picks)}.",
        f"You get {_names(analysis.yours.gets, analysis.yours.gets_picks)}.",
        _uncounted(analysis, yours=True),
        _uncounted(analysis, yours=False),
        weights_line(analysis, best_ball=bool(report.entry.league.settings.best_ball)),
    )
    return [line for line in lines if line is not None]


def _side(analysis: TradeAnalysis, *, yours: bool) -> Side:
    return analysis.yours if yours else analysis.theirs


def side_heading(analysis: TradeAnalysis, *, yours: bool) -> str:
    """What the trade does for one team, in figures, and for the other team whether it
    helps them."""
    side = _side(analysis, yours=yours)
    if side.ended is not None and not analysis.counts_later:
        return f"For {side.team_name}: nothing that counts."
    figures = _figures(side, analysis)
    if yours:
        return f"For you: {figures}."
    return f"For {side.team_name}: {figures}. {_theirs(side)}"


def side_lines(analysis: TradeAnalysis, *, yours: bool) -> list[str]:
    """Each week's change to a team's lineup, and the drops and pickups the trade makes."""
    side = _side(analysis, yours=yours)
    lines = [_week_line(week, "your" if yours else "their") for week in side.weeks]
    if abs(side.cover) >= SHOWN_COVER:
        lines.append(_cover_line(side.cover, analysis, yours=yours))
    lines += [_drop_line(drop, analysis, yours=yours) for drop in side.drops]
    if side.undropped:
        count = f"{side.undropped} more player{'' if side.undropped == 1 else 's'}"
        why = "each has no projection, is ruled out by injury or has played this week"
        if not side.weeks:
            out = side.ended is not None and side.ended.out is not None
            why = f"each has no value here{' or has played this week' if out else ''}"
        lines.append(
            f"To fit the roster {'you' if yours else 'they'} would drop {count}, and nobody "
            f"else on the team can be judged: {why}. The figures count no such drop."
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
    if side.ended is not None:
        return [
            f"The trade frees {spots}, which the figures count as nothing: room for a rookie or "
            "a free agent."
        ]
    if side.open_before == 0:
        return [f"The trade frees {spots} that no free agent is worth picking up for."]
    who = "You have" if yours else "They have"
    return [
        f"The trade frees {spots}. {who} {side.open_before} open already, so no pickup is "
        "counted for it: one worth making is worth making without the trade."
    ]


def _value_cells(label: str, player: Traded, analysis: TradeAnalysis) -> list[str]:
    value = player.value
    later = "-" if value is None or value.later is None else f"{value.later:+.1f}"
    name = named(player.outlook) if value is None else valued_name(value)
    if analysis.yours.ended is not None:
        return [label, name, later]
    cells = [label, name, "-" if value is None else f"{value.value:+.1f}"]
    if analysis.counts_later:
        cells += [later, "-" if value is None else f"{value.total:+.1f}"]
    return cells


def _pick_cells(label: str, value: PickValue, analysis: TradeAnalysis) -> list[str]:
    """A pick's row: it has no value this season, so its total is its later value."""
    later = f"{value.later:+.1f}"
    figures = [later] if analysis.yours.ended is not None else ["-", later, later]
    return [label, value.pick.described, *figures]


def value_table(analysis: TradeAnalysis) -> tuple[list[str], list[list[str]]]:
    """The values as a table: its header, and a row for each player and each pick given and
    got, with "-" for a value there is none of."""
    side = analysis.yours
    figures = ("Value", "Later", "Total") if analysis.counts_later else ("Value",)
    first = "Player or pick" if side.picks else "Player"
    header = ["", first, *(("Later",) if side.ended is not None else figures)]
    rows = [_value_cells("Give", player, analysis) for player in side.gives]
    rows += [_pick_cells("Give", value, analysis) for value in side.gives_picks]
    rows += [_value_cells("Get", player, analysis) for player in side.gets]
    rows += [_pick_cells("Get", value, analysis) for value in side.gets_picks]
    return header, rows


def _worth(players: Sequence[Traded], picks: Sequence[PickValue]) -> float:
    valued = sum(player.value.total for player in players if player.value is not None)
    return valued + sum(value.later for value in picks)


def value_summary(analysis: TradeAnalysis) -> list[str]:
    """What the players and the picks given and got are worth in all, which players have no
    value, and how far a pick may be from the average it counts."""
    side, ended = analysis.yours, analysis.yours.ended
    given = _worth(side.gives, side.gives_picks)
    got = _worth(side.gets, side.gets_picks)
    difference = got - given
    lines = [f"In all you give {given:+.1f} and get {got:+.1f}, a difference of {difference:+.1f}."]
    unvalued = [player for player in (*side.gives, *side.gets) if player.value is None]
    if unvalued:
        why = why_unvalued(ended, [player.outlook for player in unvalued])
        lines.append(f"Not valued: {_names(unvalued)}, with {why}.")
    return [*lines, *range_lines(side.picks)]


def _value_lines(analysis: TradeAnalysis) -> list[str]:
    (_, _, first, *others), rows = value_table(analysis)
    # Wide enough for a later value of a thousand points or more.
    after = "".join(f"{title:>9}" for title in others)
    lines = [f"  {VALUE_TITLE:<{NAME_WIDTH + 9}}{first:>8}{after}"]
    for label, name, value, *later in rows:
        after = "".join(f"{cell:>9}" for cell in later)
        lines.append(f"    {label:<7}{name:<{NAME_WIDTH}}{value:>8}{after}")
    lines += [f"    {line}" for line in value_summary(analysis)]
    return lines


def render_team(report: TradeReport) -> str:
    """The trade for the owner's team and for the other team, and the players' values."""
    analysis = report.analysis
    lines = [
        team_title(report.entry, report.week),
        *(f"  {line}" for line in lead_lines(report)),
        f"  {verdict_line(analysis)}",
        "",
        f"  {side_heading(analysis, yours=True)}",
    ]
    lines += [f"    - {line}" for line in side_lines(analysis, yours=True)]
    lines.append(f"  {side_heading(analysis, yours=False)}")
    lines += [f"    - {line}" for line in side_lines(analysis, yours=False)]
    lines += ["", *_value_lines(analysis)]
    return "\n".join(lines)


def _names_unsigned(analysis: TradeAnalysis) -> bool:
    """Whether the report names a player who counts with no NFL team."""
    sides = (analysis.yours, analysis.theirs)
    shown = [player.outlook for side in sides for player in (*side.gives, *side.gets)]
    shown += [drop.outlook for side in sides for drop in side.drops]
    return any(outlook.unsigned for outlook in shown)


def _names_drafted(analysis: TradeAnalysis) -> bool:
    """Whether a player in the trade is a rookie who counts his pick."""
    sides = (analysis.yours, analysis.theirs)
    traded = [player for side in sides for player in (*side.gives, *side.gets)]
    return any(player.value is not None and player.value.drafted for player in traded)


# How the verdict counts a player on injured reserve whose value counts his chance to be back.
BACK_LINEUPS_NOTE = (
    "The verdict's lineups count a player on injured reserve on either team the same way, from "
    "the week he may play. One on a reserve list takes a roster spot once he is back, and then "
    "the player worth least goes, counted at the chance that he is back."
)


def _names_back(analysis: TradeAnalysis) -> bool:
    """Whether a player in the trade is on injured reserve and counts his chance to be back."""
    sides = (analysis.yours, analysis.theirs)
    traded = [player for side in sides for player in (*side.gives, *side.gets)]
    return any(player.value is not None and player.value.back is not None for player in traded)


def notes_for(report: TradeReport, places: Places) -> list[str]:
    """The notes, with how the league counts the seasons after this one, and the backtest
    named as `places` names it."""
    analysis = report.analysis
    extra = [UNSIGNED_NOTE] if _names_unsigned(analysis) else []
    if _names_drafted(analysis):
        extra.append(DRAFTED_NOTE)
    if _names_back(analysis):
        extra += [BACK_NOTE, BACK_LINEUPS_NOTE]
    extra += TRADE_NOTES if analysis.yours.picks else ()
    yours, theirs = analysis.yours, analysis.theirs
    if analysis.ended is not None:
        how = ended_note(analysis.ended, analysis.later_cap)
        return [how, *extra, _LEFT_OUT, estimates_note(places), *report.season_notes]
    notes = list(_notes(places))
    at = notes.index(_VALUE)
    if yours.ended is not None:
        # Only the later values are shown, which the note on such a team explains.
        del notes[at]
    elif yours.idle:
        notes[at] = _VALUE_IN_YOUR_WEEKS
    elif analysis.weights is not None and later_chances(analysis.weights[0], analysis.weeks):
        # The values count your team's chance, so they are not the same for every team.
        notes[at] = _VALUE_TO_YOU
    if analysis.counts_later:
        ends = [side.ended for side in (yours, theirs) if side.ended is not None]
        out = [ended_note(ended, analysis.later_cap) for ended in ends]
        extra = [dynasty_note(analysis.later_cap), *out, *extra]
    elif report.entry.league.settings.type in KEEPER_TYPES:
        extra = [KEEPER_NOTE, *extra]
    notes[3:3] = extra
    return [*notes, *report.season_notes]


def render_text(report: TradeReport) -> str:
    notes = "\n".join((*notes_for(report, COMMANDS), ATTRIBUTION))
    return f"{render_team(report)}\n\n{notes}"
