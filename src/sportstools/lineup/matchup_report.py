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
from sportstools.lineup.best_ball import RUNS as BEST_BALL_RUNS
from sportstools.lineup.confidence import DEFENCE_LINKS, FACING, SAME_GAME_LINK
from sportstools.lineup.matchup import (
    MIN_GAIN,
    Basis,
    BestBall,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    Swap,
)
from sportstools.lineup.playoffs_report import chance_text
from sportstools.lineup.race import RUNS as RACE_RUNS
from sportstools.lineup.report import describe, describe_change, opponent, percent
from sportstools.lineup.survival import SurvivalOutlook
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.nflverse import ATTRIBUTION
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
# For `exposure` alone, which goes on with the other leagues. `matchups` ends with the error.
UNREAD = "Sleeper did not give this league's matchups for this week, so no lineup in it is counted."


def not_started(first: int) -> str:
    """Why a league that cuts the lowest score each week has no cut to survive in a week
    before its first, week `first`."""
    return f"This league's first week is week {first}, and no team is cut before it."


def later_cut(week: int, next_week: int) -> str:
    """Why a league that cuts the lowest score each week has no chance to survive to give for
    `week`, a week after the next cut's, `next_week`: which teams are left then turns on the
    cuts before it."""
    return (
        f"This league cuts a team each week, so the teams left in week {week} are not known "
        f"yet. The chance to survive is given for week {next_week}."
    )


def cut_to_come(week: int, next_week: int) -> str:
    """Why a league that cuts the lowest score each week has no chance to survive to give for
    `week`, a week after the next cut's, `next_week`, whose games are over: Sleeper has yet to
    make that cut, so one of the teams with players now will not play `week`."""
    return (
        f"Week {next_week}'s games are over, and Sleeper has yet to make its cut, so the teams "
        f"left in week {week} are not known yet."
    )


def cut_done(week: int, next_week: int) -> str:
    """Why a league that cuts the lowest score each week has no chance to survive to give for
    `week`, whose cut Sleeper has made, with your team still in: the next is `next_week`'s."""
    return (
        f"Sleeper has made week {week}'s cut, and your team is still in. Week {next_week}'s cut "
        "is next."
    )


NO_RIVAL_PLAYERS = "Your opponent has no players who can score this week."
MEDIAN = (
    "This league also plays each team against the league's median score each week. That "
    "game is left out."
)
MEDIAN_HOW = (
    "This league also plays each team against the league's median score each week: a win "
    "for the top half of the week's scores. Every other team counts as its lineup is set "
    f"now, and the week is played out {RACE_RUNS:,} times from a fixed seed."
)
BEST_BALL_SET = (
    "Sleeper sets the lineup itself in a best-ball league, so there is nothing to choose."
)
BEST_BALL_HOW = (
    "In a best-ball league Sleeper starts each team's highest-scoring lineup once the week "
    "is over. Each player's score is drawn around the points he counts for, independent of "
    f"the others, each team's best lineup is taken from the draws, and the week is played "
    f"out {BEST_BALL_RUNS:,} times from a fixed seed. The projected scores are those of the "
    "best lineups, and the players listed are everyone who can score."
)
BEST_BALL_MEDIAN_HOW = (
    "This league also plays each team against the league's median score each week: a win "
    "for the top half of the week's scores. Every other team scores its best lineup of the "
    "week too, from players drawn the same way, and a tie at the line between the halves "
    "shares the places left above it."
)
BEST_BALL_MINE_TITLE = "Your players who can score"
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

# The words for a league that cuts the lowest score each week, where the chance to survive the
# week's cut takes the place of the chance to win.
SURVIVE_BEST_ALREADY = (
    f"No bench player raises the chance to survive the cut by {MIN_GAIN * 100:g} percentage "
    "points or more, so the lineup with the most expected points also gives the best chance."
)
# Which helps, as the first swap listed says: it starts a player whose score can swing more
# than the starter's, or less.
SWING_HIGH = "A score that can swing high helps here."
STEADIER = "A steadier score helps here."
SURVIVAL_LEAD = (
    "Each team left, with its projected score as set and its chance to have the lowest score "
    "this week:"
)
BEST_BALL_SURVIVAL_LEAD = (
    "Each team left, with the projected score of its best lineup and its chance to have the "
    "lowest score this week:"
)
SURVIVAL_HEADER = ("Team", "Points", "+/-", "Lowest")
SURVIVAL_HOW = (
    "In a league that cuts the lowest score each week, the chance to survive is the chance "
    "that your score is not the lowest of the teams left. Each team's score is treated as in "
    "the chance to win, and as independent of every other team's, so the chance is worked out "
    "exactly, without a simulation. Every other team counts as its lineup is set now, with the "
    "points so far. A tie for the lowest score is split evenly, since Sleeper does not document "
    "how it breaks one."
)
BEST_BALL_SURVIVAL_HOW = (
    "In a league that cuts the lowest score each week, the chance to survive is the share of "
    "those runs in which your best lineup does not score the least of the teams left, every "
    "team left scoring its best lineup of the draws. A tie for the lowest score is split "
    "evenly, since Sleeper does not document how it breaks one."
)


_HOW = (
    "The chance to win treats each starter's score as the start/sit calls do: spread "
    "normally around his projection, and independent of the others except that two players "
    f"in one game, on either team, are linked by the same setting as those calls, which is "
    f"{SAME_GAME_LINK:g}. A team defence has links of its own to the players in its game, the "
    f"strongest {DEFENCE_LINKS[(FACING, 'QB')]:g} with the quarterback it faces. A team's score "
    "is the sum of its starters'.",
    "A starter whose game is over counts at his points in Sleeper, and so does one his NFL team "
    "let go after his game. One whose game is on counts "
    "at his points so far and the share of his projection for the time left, taking a game to "
    "last three and a half hours from kickoff and to score at an even rate. A team defence's "
    "points so far and its projection count by the time gone and the time left, since what its "
    "points allowed score only falls as the game goes on. Any other starter on a bye, "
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
    # In a league that cuts the lowest score each week, the chance to survive the week's cut,
    # in place of `outlook`. None otherwise, and when `skipped` says why there is none.
    survival: SurvivalOutlook | None = None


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


def titles(outlook: MatchupOutlook) -> tuple[str, str]:
    """The titles of your side and your opponent's: the starters, or in a best-ball league
    everyone who can score."""
    name = outlook.opponent.team_name
    if outlook.best_ball is not None:
        return BEST_BALL_MINE_TITLE, f"Players who can score for {name}"
    return MINE_TITLE, their_title(name)


def label(entry: Entry) -> str:
    """What a starter's points are, when they are not his projection. Empty when they are."""
    if entry.basis is Basis.LIVE:
        return f"{entry.so_far:.1f} so far, game on"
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


def _best_ball_headline(found: BestBall) -> list[str]:
    """The chance to win and the projected scores of each team's best lineup, then the chance
    to win the game against the median in a league that plays one."""
    lines = [
        f"Chance to win: {percent(found.chance)}, with each team scoring its best lineup of "
        "the week.",
        f"Projected score: {found.points:.1f} ± {found.spread:.1f} against "
        f"{found.their_points:.1f} ± {found.their_spread:.1f}.",
    ]
    if found.median is not None:
        lines.append(
            "Chance to finish in the top half of the week's scores, for the game against the "
            f"median: {percent(found.median)}, with each team scoring its best lineup."
        )
    return lines


def median_line(outlook: MatchupOutlook) -> str | None:
    """The chance to win the game against the median, or None without one."""
    if outlook.median is None:
        return None
    line = (
        "Chance to finish in the top half of the week's scores, for the game against the "
        f"median: {percent(outlook.median)} with your lineup as set"
    )
    if outlook.recommended_median is None:
        return f"{line}."
    return f"{line}, {percent(outlook.recommended_median)} with the start/sit changes."


def headline(outlook: MatchupOutlook) -> list[str]:
    """The chance to win and the projected scores, as set and with the changes.

    In a playoff round over two weeks the chance is for the round, and the other week's score
    follows this week's in the order the weeks are played, then the round's score so far and
    its projected total. In a league that plays the median, the chance to win that game
    follows. In a best-ball league it is the chance for each team's best lineup.
    """
    if outlook.best_ball is not None:
        return _best_ball_headline(outlook.best_ball)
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
    median = median_line(outlook)
    if median is not None:
        lines.append(median)
    if other is None:
        return lines
    if other.week < other.this_week:
        return [lines[0], _other_score(other), lines[1], *round_total(outlook)]
    return [*lines, _other_score(other), *round_total(outlook)]


def brief(team: TeamMatchup) -> str | None:
    """The first line of `headline`, or of `survival_headline`, in a few words, as the digest's
    notification has room for: the chance to win the matchup, the round when that is over two
    weeks, or to survive the week's cut, as set and with the start/sit changes. In a best-ball
    league the chance is for this week alone, and says so in such a round (`cautions`). None
    where the chance is left out."""
    found: MatchupOutlook | SurvivalOutlook
    if team.survival is not None:
        what, found = "survive", team.survival
    elif team.outlook is not None:
        what, found = "win" if team.outlook.other is None else "round", team.outlook
        if found.best_ball is not None and found.best_ball.round_weeks:
            what = "win this week"
    else:
        return None
    if found.recommended is None or found.recommended_chance is None:
        return f"{what} {percent(found.chance)}"
    return f"{what} {percent(found.chance)} → {percent(found.recommended_chance)}"


def describe_swap(swap: Swap, chance: float, goal: str = "win") -> str:
    """A swap that raises the chance to `goal`, such as "win" or "survive the cut", and what
    it costs."""
    cost = (
        f"gives up {swap.cost:.1f} expected points"
        if swap.cost >= 0.05  # noqa: PLR2004 - what rounds to 0.1 points or more
        else "gives up no expected points"
    )
    return (
        f"Starting {describe(swap.start)} in place of {swap.sit.name} at {swap.slot} {cost} "
        f"and raises the chance to {goal} from {percent(chance)} to {percent(swap.chance)}: "
        f"his projection typically misses by {swap.start.spread or 0.0:.1f} points, against "
        f"{swap.sit.spread or 0.0:.1f}."
    )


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
    if outlook.best_ball is not None:
        return [BEST_BALL_SET]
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
            "start/sit engine would set it, with the injury statuses of today, of which Out and "
            "Doubtful cover only the next week to be played. The lineups and the statuses may "
            "change."
        )
    return lines


def _best_ball_cautions(outlook: MatchupOutlook, found: BestBall, *, median: bool) -> list[str]:
    """What the chance in a best-ball league leaves out or rests on."""
    entries = (*outlook.mine.entries, *outlook.opponent.entries)
    lines = []
    unprojected = [entry for entry in entries if entry.basis is Basis.UNPROJECTED]
    if unprojected:
        lines.append(f"No projection, so each counts as 0: {_named(unprojected)}.")
    live = [entry for entry in entries if entry.basis is Basis.LIVE]
    if live:
        lines.append(
            f"Games on now, counted at the points so far and the share of each projection for "
            f"the time left, which is rough: {_named(live)}. Run this again once they end."
        )
    lines.append(BEST_BALL_HOW)
    if found.round_weeks:
        lines.append(
            f"This playoff round lasts weeks {_weeks(found.round_weeks)}, but in a best-ball "
            "league the chance is for this week alone."
        )
    if found.median is not None:
        lines.append(BEST_BALL_MEDIAN_HOW)
    elif median:
        lines.append(MEDIAN)
    return lines


def cautions(outlook: MatchupOutlook, *, median: bool, unpaired: int | None = None) -> list[str]:
    """What the figures leave out or rest on, for this matchup.

    `median` says the league also plays each team against its median score: the outlook's
    chance to win that game is explained, or, without one, the game is said to be left out.
    Once every game of the week has kicked off your opponent can change nothing, so a slot that
    will not score is only listed with theirs.
    """
    if outlook.best_ball is not None:
        return _best_ball_cautions(outlook, outlook.best_ball, median=median)
    lines = []
    theirs = outlook.opponent
    missing = len(theirs.without_scores())
    if missing and not outlook.locked:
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
    live = [entry for mine, rival in weeks for entry in (*mine.live(), *rival.live())]
    if live:
        lines.append(
            f"Games on now, counted at the points so far and the share of each projection for "
            f"the time left, which is rough: {_named(live)}. Run this again once they end."
        )
    lines += _round_cautions(other, unpaired)
    if outlook.median is not None:
        lines.append(MEDIAN_HOW)
    elif median:
        lines.append(MEDIAN)
    return lines


GOAL = "survive the cut"


def survival_headline(outlook: SurvivalOutlook) -> list[str]:
    """The chance to survive the week's cut and the projected score, as set and with the
    changes, or in a best-ball league for your best lineup, then how many teams are left."""
    what = "Chance to survive this week's cut"
    if outlook.best_ball is not None:
        score = outlook.best_ball.scores[outlook.mine_id]
        lines = [
            (
                f"{what}: {percent(outlook.chance)}, with each team scoring its best lineup of "
                "the week."
            ),
            f"Projected score: {score.points:.1f} ± {score.spread:.1f}.",
        ]
    elif outlook.recommended is None or outlook.recommended_chance is None:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set.",
            f"Projected score: {_score(outlook.mine)}.",
        ]
    else:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set, "
            f"{percent(outlook.recommended_chance)} with the start/sit changes.",
            f"Projected score: {_score(outlook.mine)} as set and {_score(outlook.recommended)} "
            "with the changes.",
        ]
    return [*lines, f"{outlook.teams} teams are left, and the lowest score this week is cut."]


def survival_risk(outlook: SurvivalOutlook) -> list[str]:
    """Whether a riskier or a steadier choice than the most expected points helps the chance to
    survive, as the first swap that raises it says, or why nothing is left to choose."""
    if outlook.best_ball is not None:
        return [BEST_BALL_SET]
    if outlook.locked:
        return [WEEK_LOCKED]
    if outlook.mine.locked:
        return [STARTERS_LOCKED]
    if not outlook.swaps:
        return [SURVIVE_BEST_ALREADY]
    first = outlook.swaps[0]
    lead = SWING_HIGH if (first.start.spread or 0.0) > (first.sit.spread or 0.0) else STEADIER
    chance = outlook.best_chance
    return [lead, *(describe_swap(swap, chance, GOAL) for swap in outlook.swaps)]


def survival_lead(outlook: SurvivalOutlook) -> str:
    """The line that leads into the table of the teams left."""
    return SURVIVAL_LEAD if outlook.best_ball is None else BEST_BALL_SURVIVAL_LEAD


def survival_title(outlook: SurvivalOutlook) -> str:
    """The title of your side: your starters as set, or in a best-ball league everyone who can
    score."""
    return MINE_TITLE if outlook.best_ball is None else BEST_BALL_MINE_TITLE


def survival_rows(outlook: SurvivalOutlook) -> list[tuple[str, str, str, str]]:
    """Every team left, the likeliest to have the lowest score first, in the order of
    `SURVIVAL_HEADER`: its name, yours marked, its projected score and spread as set, or in a
    best-ball league its best lineup's, and its chance to have the week's lowest score."""
    sides = {**outlook.others, outlook.mine_id: outlook.mine}
    scores = outlook.scores()
    teams = sorted(
        sides, key=lambda team: (-outlook.lowest.get(team, 0.0), scores[team].points, team)
    )
    return [
        (
            sides[team].team_name + (" (you)" if team == outlook.mine_id else ""),
            f"{scores[team].points:.1f}",
            f"{scores[team].spread:.1f}",
            chance_text(outlook.lowest.get(team, 0.0)),
        )
        for team in teams
    ]


def survival_table(outlook: SurvivalOutlook) -> list[str]:
    """The rows of `survival_rows` under their header, lined up for the terminal."""
    widths = (8, 6, 8)
    lines = []
    for name, *cells in [SURVIVAL_HEADER, *survival_rows(outlook)]:
        figures = "".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=True))
        lines.append(f"{name:<{NAME_WIDTH}}{figures}")
    return lines


def _with_others(mine: Sequence[Entry], others: int, *, players: str = "starters") -> str:
    """Your players in `mine`, each named once, then how many other teams have some too, as
    their `players`: their starters, or in a best-ball league their players."""
    named = [_named(mine)] if mine else []
    if others:
        named.append(f"{players} of {_plural(others, 'other team')}")
    return " and ".join(named)


def survival_cautions(outlook: SurvivalOutlook) -> list[str]:
    """What the chance to survive leaves out or rests on, for this league.

    In a best-ball league no team sets a lineup, so no slot is left to change, and every
    player who can score is counted, on your team and the others'. Nor is one left in any
    league once every game of the week has kicked off.
    """
    lines = []
    if outlook.paired_with is not None:
        lines.append(
            f"Sleeper lists {outlook.paired_with} as your opponent this week. This league cuts "
            "the lowest score of all the teams left, so that game is left out."
        )
    others = list(outlook.others.values())
    missing = sum(1 for other in others if other.without_scores())
    if missing and outlook.best_ball is None and not outlook.locked:
        lines.append(
            f"{_plural(missing, 'other team')} {'starts' if missing == 1 else 'start'} a slot "
            "that will not score as it stands, so they may still change their lineup."
        )
    best = outlook.best
    players = "starters" if outlook.best_ball is None else "players"
    unprojected = sum(1 for other in others if other.unprojected())
    if best.unprojected() or unprojected:
        found = _with_others(best.unprojected(), unprojected, players=players)
        lines.append(f"No projection, so each counts as 0: {found}.")
    live = sum(1 for other in others if other.live())
    if best.live() or live:
        lines.append(
            "Games on now, counted at the points so far and the share of each projection for "
            f"the time left, which is rough: {_with_others(best.live(), live, players=players)}. "
            "Run this again once they end."
        )
    if outlook.best_ball is not None:
        return [*lines, BEST_BALL_HOW, BEST_BALL_SURVIVAL_HOW]
    return [*lines, SURVIVAL_HOW]


def _text_survival(title: str, outlook: SurvivalOutlook) -> str:
    """A league that cuts the lowest score each week: the chance to survive the week's cut."""
    lines = [title]
    lines += [f"  {line}" for line in survival_headline(outlook)]
    if outlook.changes:
        lines.append("  The start/sit changes")
        lines += [f"    {describe_change(change)}" for change in outlook.changes]
    lines.append("  A riskier or steadier choice")
    lines += [f"    {line}" for line in survival_risk(outlook)]
    lines.append(f"  {survival_lead(outlook)}")
    lines += [f"    {row}".rstrip() for row in survival_table(outlook)]
    lines += _starters(survival_title(outlook), outlook.mine)
    lines += [f"  - {line}" for line in survival_cautions(outlook)]
    return "\n".join(lines)


def _text_team(team: TeamMatchup, week: int) -> str:
    league, lineup, outlook = team.entry.league, team.entry.lineup, team.outlook
    title = f"{league.name} ({league.season}), week {week}"
    if lineup is not None:
        title += f": {lineup.team_name}"
    if team.survival is not None:
        return _text_survival(title, team.survival)
    if outlook is None:
        return f"{title}\n  {team.skipped or ''}".rstrip()
    lines = [f"{title} against {outlook.opponent.team_name}"]
    lines += [f"  {line}" for line in headline(outlook)]
    if outlook.changes:
        lines.append("  The start/sit changes")
        lines += [f"    {describe_change(change)}" for change in outlook.changes]
    lines.append("  A riskier or steadier choice")
    lines += [f"    {line}" for line in risk(outlook)]
    mine_title, theirs_title = titles(outlook)
    lines += _starters(mine_title, outlook.mine)
    lines += _starters(theirs_title, outlook.opponent)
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
