"""The chance to win each league's matchup this week, as text for the terminal.

The web service takes its words from here too, so the app says what the terminal says.

Everything shown comes from the owner's leagues, opponents included, so the output is
real league data and belongs outside the repository.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sportstools.lineup import alerts
from sportstools.lineup.confidence import SAME_GAME_LINK
from sportstools.lineup.matchup import (
    MIN_GAIN,
    Basis,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    Swap,
)
from sportstools.lineup.report import describe, describe_change, opponent, percent
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import joined
from sportstools.sleeper.lineup import LeagueLineup

SLOT_WIDTH = 12
NAME_WIDTH = 44

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = (
    "Sleeper sets the lineup itself in a best-ball league, so the chance to win is left out."
)
LOCKED = "Every game this week has kicked off, so nothing is left to choose. Sleeper has the score."
# A team with no game in a week of the league's playoffs, or once its season is over, is
# skipped in start/sit's words (`alerts.NO_GAME` and `alerts.season_over`). This is for a
# week without an opponent that neither covers: one outside the playoffs, or a playoff round
# Sleeper has not paired yet.
NO_OPPONENT = "Sleeper lists no opponent for this team this week."
NO_STARTERS = "Sleeper lists no starters for your opponent this week."
MEDIAN = (
    "This league also plays each team against the league's median score each week. That "
    "game is left out."
)
BEST_ALREADY = (
    f"No bench player raises the chance to win by {MIN_GAIN * 100:g} percentage points or "
    "more, so the lineup with the most expected points also gives the best chance."
)
# In place of the riskier or steadier choice, once there is nothing left to choose. A
# locked week reads as it does on the Alerts page.
WEEK_LOCKED = alerts.LOCKED
STARTERS_LOCKED = "Every starter's game has kicked off, so the lineup is locked."
ROUND = (
    "This playoff round goes to the team that scores more over both of its weeks, so the "
    "chance to win is for the round. The two weeks are taken as independent of each other."
)
MINE_TITLE = "Your starters as set"
UNDERDOG = "You are expected to lose, so a score that can swing high helps."
FAVOURITE = "You are expected to win, so a steadier score helps."


_HOW = (
    "The chance to win treats each starter's score as the start/sit calls do: spread "
    "normally around his projection, and independent of the others except that two players "
    f"in one game, on either team, are linked by the same setting as those calls, which is "
    f"{SAME_GAME_LINK:g}. A team's score is the sum of its starters'.",
    "A starter whose game is over counts at his points in Sleeper. One whose game is on counts "
    "at his points so far and the share of his projection for the time left, taking a game to "
    "last three and a half hours from kickoff and to score at an even rate. A starter on a bye, "
    "without an NFL team, ruled out or without a projection counts as 0. A questionable starter "
    "counts as if he plays, at his projection less the cut for being listed questionable.",
    "Your opponent's lineup counts as it is set now.",
)


def _notes(places: Places) -> tuple[str, ...]:
    """The notes, with the backtest named as `places` names it: a command, or a page."""
    return (
        *_HOW,
        f"These figures are estimates. {capital(places.backtest)} checks the start/sit calls "
        "against past seasons, and not this chance to win.",
    )


# The notes as the command line prints them.
NOTES = _notes(COMMANDS)


@dataclass(frozen=True)
class TeamMatchup:
    entry: LeagueLineup
    outlook: MatchupOutlook | None = None
    # Why there is no chance to win. None when there is one.
    skipped: str | None = None
    # Whether the league also plays each team against its median score.
    median: bool = False
    # The other week of a playoff round over two weeks, when Sleeper does not pair the same
    # two teams in it, so the chance is for this week alone. None otherwise.
    unpaired: int | None = None


@dataclass(frozen=True)
class MatchupReport:
    season: int
    week: int
    generated: datetime
    teams: Sequence[TeamMatchup]
    # The note after the report's own: what the source of the projections does not know.
    source_note: str = ""
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def their_title(team_name: str) -> str:
    """The title of the opponent's starters."""
    return f"Starters for {team_name}"


# What a starter's points are when they are his projection from the betting lines on his
# game, which the cautions say more of.
LINES = "betting lines"


def label(entry: Entry) -> str:
    """What a starter's points are, when they are not his projection from past games. Empty
    when they are."""
    if entry.basis is Basis.LIVE:
        return f"{entry.so_far:.1f} so far, game on"
    if (
        entry.basis is Basis.PROJECTED
        and entry.player is not None
        and entry.player.lines is not None
    ):
        return LINES
    labels = {
        Basis.SCORED: "scored",
        Basis.OUT: "ruled out",
        Basis.BYE: "bye",
        Basis.NO_TEAM: "no NFL team",
        Basis.UNPROJECTED: "no projection",
    }
    return labels.get(entry.basis, "")


def _row(entry: Entry) -> str:
    slot = f"    {entry.slot:<{SLOT_WIDTH}}"
    if entry.player is None:
        return f"{slot}{'(nobody)':<{NAME_WIDTH}}{'':<6}{entry.points:>6.1f}"
    spread = f"{entry.spread:.1f}" if entry.spread else ""
    row = (
        f"{slot}{describe(entry.player):<{NAME_WIDTH}}{opponent(entry.player):<6}"
        f"{entry.points:>6.1f}{spread:>6}  {label(entry)}"
    )
    return row.rstrip()


HEADER = f"{'Slot':<{SLOT_WIDTH}}{'Player':<{NAME_WIDTH}}{'Opp':<6}{'Points':>6}{'+/-':>6}"


def _starters(title: str, team: Side) -> list[str]:
    return [f"  {title}", f"    {HEADER}", *(_row(entry) for entry in team.entries)]


def _score(team: Side) -> str:
    return f"{team.points:.1f} ± {team.spread:.1f}"


def _weeks(weeks: Sequence[int]) -> str:
    return " and ".join(str(week) for week in weeks)


def _other_score(other: OtherWeek) -> str:
    """The round's other week: its score, or the score projected for it."""
    mine, theirs, week = other.mine, other.opponent, other.week
    if other.counted is Counted.PLAYED:
        # To the hundredth, as Sleeper scores, so that a close week is not shown as level.
        lead = round(mine.points - theirs.points, 2)
        where = f"{abs(lead):.2f} points {'ahead' if lead > 0 else 'behind'}" if lead else "level"
        return (
            f"Final score in week {week}: {mine.points:.2f} against {theirs.points:.2f}, so you "
            f"start week {other.this_week} {where}."
        )
    how = (
        "as set, with the points so far"
        if other.counted is Counted.SET
        else "with the lineup the start/sit engine would set for each team"
    )
    return f"Projected score in week {week}, {how}: {_score(mine)} against {_score(theirs)}."


def _total(*weeks: Side) -> str:
    """A team's projected score over the round's weeks, which are independent of each other."""
    points = sum(team.points for team in weeks)
    spread = math.sqrt(sum(team.spread**2 for team in weeks))
    return f"{points:.1f} ± {spread:.1f}"


def round_total(outlook: MatchupOutlook) -> list[str]:
    """Over a playoff round of two weeks: the points scored so far, and the projected total.

    The points so far are Sleeper's, to the hundredth, for the starters whose games have
    kicked off in either week. Empty outside such a round.
    """
    other = outlook.other
    if other is None:
        return []
    weeks = {
        other.this_week: (outlook.mine, outlook.opponent),
        other.week: (other.mine, other.opponent),
    }
    lines = []
    started = [week for week in other.weeks if any(team.started for team in weeks[week])]
    if started:
        mine = sum(weeks[week][0].so_far for week in started)
        theirs = sum(weeks[week][1].so_far for week in started)
        line = f"Round score so far, from {'week' if len(started) == 1 else 'weeks'} "
        line += f"{_weeks(started)}: {mine:.2f} against {theirs:.2f}."
        to_come = [week for week in other.weeks if week not in started]
        if to_come:
            line += f" Week {to_come[0]} is still to play."
        lines.append(line)
    theirs_total = _total(outlook.opponent, other.opponent)
    if outlook.recommended is None:
        lines.append(
            f"Projected round total: {_total(outlook.mine, other.mine)} against {theirs_total}."
        )
    else:
        lines.append(
            f"Projected round total: {_total(outlook.mine, other.mine)} as set and "
            f"{_total(outlook.recommended, other.mine)} with the changes, against {theirs_total}."
        )
    return lines


def headline(outlook: MatchupOutlook) -> list[str]:
    """The chance to win and the projected scores, as set and with the changes.

    In a playoff round over two weeks the chance is for the round, and the other week's score
    follows this week's in the order the weeks are played, then the round's score so far and
    its projected total.
    """
    other = outlook.other
    what = (
        "Chance to win"
        if other is None
        else f"Chance to win the round of weeks {_weeks(other.weeks)}"
    )
    score = "Projected score" if other is None else f"Projected score in week {other.this_week}"
    if outlook.recommended is None or outlook.recommended_chance is None:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set.",
            f"{score}: {_score(outlook.mine)} against {_score(outlook.opponent)}.",
        ]
    else:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set, "
            f"{percent(outlook.recommended_chance)} with the start/sit changes.",
            f"{score}: {_score(outlook.mine)} as set and {_score(outlook.recommended)} "
            f"with the changes, against {_score(outlook.opponent)}.",
        ]
    if other is None:
        return lines
    if other.week < other.this_week:
        return [lines[0], _other_score(other), lines[1], *round_total(outlook)]
    return [*lines, _other_score(other), *round_total(outlook)]


def describe_swap(swap: Swap, chance: float) -> str:
    """A swap that raises the chance to win, and what it costs.

    Either player may be projected from the betting lines on his week-1 game, and the bench
    player is in neither lineup the cautions name, so the swap says so itself, with his ±
    range, which the chance rests on.
    """
    cost = (
        f"gives up {swap.cost:.1f} expected points"
        if swap.cost >= 0.05  # noqa: PLR2004 - what rounds to 0.1 points or more
        else "gives up no expected points"
    )
    text = (
        f"Starting {describe(swap.start)} in place of {swap.sit.name} at {swap.slot} {cost} "
        f"and raises the chance to win from {percent(chance)} to {percent(swap.chance)}: his "
        f"projection typically misses by {swap.start.spread or 0.0:.1f} points, against "
        f"{swap.sit.spread or 0.0:.1f}."
    )
    lined = [player.name for player in (swap.start, swap.sit) if player.lines is not None]
    if len(lined) == 1:
        text += (
            f" {lined[0]} is projected from betting lines, not checked on past seasons, and his "
            "± range is the usual one for his position and projection size, measured on other "
            "projections."
        )
    elif lined:
        text += (
            f" {joined(lined)} are projected from betting lines, not checked on past seasons, "
            "and their ± ranges are the usual ones for their positions and projection sizes, "
            "measured on other projections."
        )
    return text


def locked(outlook: MatchupOutlook) -> str | None:
    """Why the lineup can no longer change, or None while it can.

    In the first week of a playoff round over two weeks, it adds that the next week's lineup
    is still to set.
    """
    if outlook.locked:
        line = WEEK_LOCKED
    elif outlook.mine.locked:
        line = STARTERS_LOCKED
    else:
        return None
    other = outlook.other
    if other is not None and other.week > other.this_week:
        line += f" Week {other.week}'s lineup is still to set."
    return line


def risk(outlook: MatchupOutlook) -> list[str]:
    """Whether a riskier or a steadier choice than the most expected points helps.

    Once the lineup is locked, it says so instead, since nothing is left to choose.
    """
    why = locked(outlook)
    if why is not None:
        return [why]
    if not outlook.swaps:
        return [BEST_ALREADY]
    lead = UNDERDOG if outlook.best_chance < 0.5 else FAVOURITE  # noqa: PLR2004 - an even game
    return [lead, *(describe_swap(swap, outlook.best_chance) for swap in outlook.swaps)]


def _named(entries: Sequence[Entry]) -> str:
    """The players in the entries, each named once, in their order."""
    named = {entry.player.player_id: entry.player for entry in entries if entry.player}
    return ", ".join(describe(player) for player in named.values())


def _round_cautions(other: OtherWeek | None, unpaired: int | None) -> list[str]:
    """What the chance over a playoff round of two weeks rests on, or why it is left out."""
    if unpaired is not None:
        return [
            f"This playoff round lasts two weeks, but Sleeper does not pair the same two teams "
            f"in week {unpaired}, so the chance is for this week alone."
        ]
    if other is None:
        return []
    lines = [ROUND]
    if other.counted is Counted.ADVISED:
        lines.append(
            f"Nobody has set a lineup for week {other.week} yet, so each team counts as the "
            "start/sit engine would set it, with the injury statuses of today. Either may "
            "change."
        )
    return lines


def cautions(outlook: MatchupOutlook, *, median: bool, unpaired: int | None = None) -> list[str]:
    """What the figures leave out or rest on, for this matchup."""
    lines = []
    theirs = outlook.opponent
    missing = len(theirs.without_scores())
    if missing:
        lines.append(
            f"{theirs.team_name} starts {_plural(missing, 'slot')} that will not score as it "
            "stands, so they may still change their lineup."
        )
    other = outlook.other
    weeks = [(outlook.best, theirs)]
    if other is not None:
        weeks.append((other.mine, other.opponent))
    unprojected = [
        entry for mine, rival in weeks for entry in (*mine.unprojected(), *rival.unprojected())
    ]
    if unprojected:
        lines.append(f"No projection, so each counts as 0: {_named(unprojected)}.")
    lined = [
        entry
        for team in (outlook.mine, *(side for pair in weeks for side in pair))
        for entry in team.entries
        if entry.basis in (Basis.PROJECTED, Basis.LIVE)
        and entry.player is not None
        and entry.player.lines is not None
    ]
    if lined:
        lines.append(
            "Projected from betting lines, not checked on past seasons, nor are their ± ranges, "
            f"which the win chance counts: {_named(lined)}."
        )
    live = [entry for mine, rival in weeks for entry in (*mine.live(), *rival.live())]
    if live:
        lines.append(
            f"Games on now, counted at the points so far and the share of each projection for "
            f"the time left, which is rough: {_named(live)}. Run this again once they end."
        )
    lines += _round_cautions(other, unpaired)
    if median:
        lines.append(MEDIAN)
    return lines


def _text_team(team: TeamMatchup, week: int) -> str:
    league, lineup, outlook = team.entry.league, team.entry.lineup, team.outlook
    title = f"{league.name} ({league.season}), week {week}"
    if lineup is not None:
        title += f": {lineup.team_name}"
    if outlook is None:
        return f"{title}\n  {team.skipped or ''}".rstrip()
    lines = [f"{title} against {outlook.opponent.team_name}"]
    lines += [f"  {line}" for line in headline(outlook)]
    if outlook.changes:
        lines.append("  The start/sit changes")
        lines += [f"    {describe_change(change)}" for change in outlook.changes]
    lines.append("  A riskier or steadier choice")
    lines += [f"    {line}" for line in risk(outlook)]
    lines += _starters(MINE_TITLE, outlook.mine)
    lines += _starters(their_title(outlook.opponent.team_name), outlook.opponent)
    lines += [
        f"  - {line}" for line in cautions(outlook, median=team.median, unpaired=team.unpaired)
    ]
    return "\n".join(lines)


def notes(report: MatchupReport, places: Places) -> list[str]:
    lines = list(_notes(places))
    if report.source_note:
        lines.append(report.source_note)
    return [*lines, *report.season_notes, ATTRIBUTION]


def render_text(report: MatchupReport) -> str:
    heading = f"Chance to win in week {report.week} of {report.season}"
    sections = [heading, *(_text_team(team, report.week) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report, COMMANDS))
