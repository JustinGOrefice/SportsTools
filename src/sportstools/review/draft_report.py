"""The review of the owner's drafts, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository. The figures are results, so they keep two decimal places,
as the review of the lineups does.
"""

from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.review.draft import NEIGHBOURS, Alternative, DraftSummary, GradedPick
from sportstools.review.draft_review import DraftReview, DraftsReview, TeamDrafts
from sportstools.review.report import amount, counted, ended_line, graded_line
from sportstools.review.today import DraftWorths, PickWorth
from sportstools.waivers.report import KEEPER_TYPES, unread_line, weeks_label

NOTES = (
    "Points are worked out from nflverse's statistics for the weeks graded, under the "
    "league's own rules. They can differ a little from Sleeper's own.",
    "The going rate of a pick is the average scored by the players of the same position "
    f"picked nearest to it: up to {NEIGHBOURS} before it and {NEIGHBOURS} after. It says what "
    "the league got for that position at that point in the draft.",
    "The first players picked at a position have nobody before them to be set against, "
    "which flatters them a little.",
    "Still on the board means picked later in the draft, or not taken in any of the "
    "league's drafts. It is hindsight: it shows what was there, not what could have been "
    "known.",
    "Both measures are results. An injury counts against a pick as much as a bad choice "
    "does, and nobody knew either on draft day. The tool gave no advice on the draft, so it "
    "has no pick of its own to compare.",
    "A player the statistics could not be matched to counts as not having played. A team "
    "defence counts its team's games.",
    "A pick counts for the team that made it. Sleeper leaves a traded pick in its first "
    "owner's column of the draft board, which is how a trade is told. What a pick was "
    "traded for is not looked at.",
)

KEEPER_NOTE = (
    "This is a keeper or dynasty league. A pick there can be worth more than this season, "
    "which is all that is counted here."
)

LATER_KEEPER_NOTE = (
    "This is a dynasty league. The points and going rates count this season only; draft day "
    "against today counts the seasons after it too."
)

CARRIED_OVER_NOTE = (
    "Rosters carry over in this league, so the players already on them were not there to "
    "pick. Only the players picked later and that year's undrafted rookies count as still "
    "on the board."
)

# The mark on a pick the team made with a pick it traded for, and what it stands for.
TRADED_FOR = "*"
TRADED_FOR_NOTE = f"{TRADED_FOR} made with a pick your team traded for."

TRADED_AWAY_TITLE = "Picks your team traded away, and what was taken with them"

PLAYER_WIDTH = 34

# The columns of a table of picks.
PICK_COLUMNS = (
    "Pick",
    "Player",
    "Points",
    "Games",
    "Going rate",
    "Against it",
    "Best still on the board at his position",
)

NO_STATISTICS = "no statistics for his position"
KEPT = "kept from last season, so not picked from the board"


# The columns of the table of picks on draft day against today.
TODAY_COLUMNS = ("Pick", "Player", "Draft day", "Today", "Change")

TODAY_TITLE = "Draft day against today"

NOT_VALUED = "no value today"


def _header() -> str:
    pick, player, points, games, rate, against, best = PICK_COLUMNS
    return (
        f"  {pick:<7}{player:<{PLAYER_WIDTH}}{points:>9}{games:>7}{rate:>12}{against:>12}  {best}"
    )


HEADER = _header()


def title(report: DraftsReview) -> str:
    return f"Review of your teams' picks in the {report.season} drafts"


def ordinal(number: int) -> str:
    """A place in an order: 1st, 2nd, 3rd, 4th, 11th."""
    teens = 10 < number % 100 < 14  # noqa: PLR2004 - 11th, 12th and 13th, not 11st
    suffix = "th" if teens else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def label(graded: GradedPick, *, mark_trades: bool = False) -> str:
    """Where a pick was made: the round, and the pick within it.

    `mark_trades` adds the mark to a pick that came from another team.
    """
    mark = TRADED_FOR if mark_trades and graded.pick.traded_from else ""
    return f"{graded.pick.round}.{graded.pick.slot:02d}{mark}"


def describe(graded: GradedPick) -> str:
    pick = graded.pick
    return f"{pick.name} ({pick.position})" if pick.position else pick.name


def describe_draft(review: DraftReview) -> str:
    """The kind and size of a draft, as far as Sleeper gives them."""
    kind = f"{review.draft.type} draft" if review.draft.type else "draft"
    rounds, teams = review.draft.settings.rounds, review.draft.settings.teams
    article = "An" if kind[0] in "aeiou" else "A"
    if rounds is None or teams is None:
        return f"{article} {kind}."
    return f"{article} {kind} of {counted(rounds, 'round')} and {counted(teams, 'team')}."


def rate_line(summary: DraftSummary) -> str:
    """The team's picks against their going rates, and its place among the teams."""
    if not summary.picks:
        return "Your team made no pick."
    made = f"Your team made {counted(summary.picks, 'pick')}."
    if not summary.rated:
        return f"{made} None has a going rate to be set against."
    one = summary.rated == 1
    if summary.rated == summary.picks:
        subject = "It has" if one else "They have"
    elif one:
        subject = "The one with a going rate has"
    else:
        subject = f"The {summary.rated} with a going rate have"
    margin = summary.against_rate
    if margin == 0:
        against = "which is level with it"
    else:
        side = "ahead of" if margin > 0 else "behind"
        against = f"so {'it is' if one else 'they are'} {amount(abs(margin))} {side} it"
    place = ""
    if summary.rank is not None and summary.drafters > 1:
        place = f" That is {ordinal(summary.rank)} of the {summary.drafters} teams."
    return (
        f"{made} {subject} scored {amount(summary.points)} points where the going rate "
        f"{'is' if one else 'comes to'} {amount(summary.going_rate)}, {against}.{place}"
    )


def _extreme(graded: GradedPick) -> str:
    return f"{graded.pick.name} in round {graded.pick.round} ({graded.against_rate:+,.2f})"


def spread_line(summary: DraftSummary) -> str | None:
    """How many picks beat their going rate, and the two furthest from it.

    None with fewer than two rated picks, which the line before already covers.
    """
    if summary.best is None or summary.worst is None or summary.rated < 2:  # noqa: PLR2004
        return None
    return (
        f"{summary.ahead} beat the going rate and {summary.behind} fell short of it. The "
        f"best against it was {_extreme(summary.best)}, and the worst "
        f"{_extreme(summary.worst)}."
    )


def hindsight_line(summary: DraftSummary) -> str | None:
    """How many picks a player still on the board went on to outscore."""
    graded, unbeaten = summary.graded, summary.unbeaten
    if not graded:
        return None
    start = "With the results in hand,"
    board = "a player of the same position still on the board"
    if graded == 1:
        outcome = f"no {board[2:]} outscored" if unbeaten else f"{board} outscored"
        return f"{start} {outcome} your graded pick."
    if unbeaten == graded:
        return f"{start} no {board[2:]} outscored any of your {graded} graded picks."
    if not unbeaten:
        return f"{start} {board} outscored each of your {graded} graded picks."
    return (
        f"{start} {unbeaten} of your {graded} graded picks {'was' if unbeaten == 1 else 'were'} "
        f"the best left at {'its' if unbeaten == 1 else 'their'} position, and {board} "
        f"outscored the other {graded - unbeaten}."
    )


def trades_line(review: DraftReview) -> str | None:
    """How many picks the team traded for, and how many of its own it traded away."""
    acquired = sum(1 for graded in review.picks if graded.pick.traded_from)
    away = len(review.traded_away)
    gave = f"traded {counted(away, 'pick')} of its own away"
    if not acquired:
        return f"Your team {gave}." if away else None
    made = (
        f"Your team made {acquired} of those picks with "
        f"{'a pick' if acquired == 1 else 'picks'} it traded for"
    )
    return f"{made}, and {gave}." if away else f"{made}."


def late_line(review: DraftReview) -> str | None:
    """Which weeks count for a draft that ended after the season had begun."""
    if not review.late_weeks:
        return None
    return (
        "It ended after the season had begun, so its picks are graded on "
        f"{weeks_label(review.late_weeks)} only."
    )


def summary_lines(review: DraftReview) -> list[str]:
    """A draft in a few sentences."""
    lines = [describe_draft(review)]
    if review.skipped is not None or review.summary is None:
        return [*lines, review.skipped or ""]
    late = late_line(review)
    if late:
        lines.append(late)
    lines += [
        line
        for line in (
            rate_line(review.summary),
            trades_line(review),
            spread_line(review.summary),
            hindsight_line(review.summary),
            today_line(review),
        )
        if line
    ]
    if review.carried_over:
        lines.append(CARRIED_OVER_NOTE)
    return lines


def _worths(review: DraftReview) -> list[tuple[GradedPick, PickWorth]]:
    """The owner's picks with their worth on draft day and today."""
    if review.worths is None:
        return []
    found = review.worths.picks
    return [
        (graded, found[graded.pick.pick_no])
        for graded in review.picks
        if graded.pick.pick_no in found
    ]


def _moved(graded: GradedPick, change: float) -> str:
    return f"{graded.pick.name} ({change:+,.2f})"


def today_line(review: DraftReview) -> str | None:
    """The owner's picks on draft day against today, added up, and the two that moved most.

    None when the league has no worth today, or no pick has both.
    """
    compared = [(graded, worth) for graded, worth in _worths(review) if worth.change is not None]
    if not compared:
        return None
    then = sum(worth.then or 0.0 for _, worth in compared)
    now = sum(worth.now or 0.0 for _, worth in compared)
    change = round(now - then, 2)
    one = len(compared) == 1
    subject = (
        "your pick's place was" if one else f"the places of {len(compared)} of your picks were"
    )
    if len(compared) == len(review.picks) and not one:
        subject = "your picks' places were"
    verdict = "level" if change == 0 else f"{change:+,.2f}"
    line = (
        f"On draft day {subject} worth {amount(then)}, and the "
        f"{'player is' if one else 'players are'} worth {amount(now)} today: {verdict}."
    )
    if one:
        return line
    risen = max(compared, key=lambda pair: pair[1].change or 0.0)
    fallen = min(compared, key=lambda pair: pair[1].change or 0.0)
    parts = []
    if (risen[1].change or 0.0) > 0:
        parts.append(f"the one that rose most was {_moved(risen[0], risen[1].change or 0.0)}")
    if (fallen[1].change or 0.0) < 0:
        parts.append(f"the one that fell most was {_moved(fallen[0], fallen[1].change or 0.0)}")
    if not parts:
        return line
    moved = ", and ".join(parts)
    return f"{line} {moved[0].upper()}{moved[1:]}."


def today_basis(worths: DraftWorths) -> str:
    """How draft day and today are measured, in a sentence or two, then that every week counts in
    full where the chances they would count at are not known."""
    if worths.ended:
        covers = "in the seasons after this one"
    elif worths.counts_later:
        covers = "for the rest of this season and the seasons after it"
    else:
        covers = "for the rest of this season"
    now = f"Today is what the player is worth over a replacement player {covers}"
    if worths.rookie:
        then = (
            "Draft day is what the rookies taken with that number of pick went on to add, on the "
            "same scale."
        )
    else:
        then = (
            "Draft day is what the pick's place at the position is worth today: the third running "
            "back taken is set against today's third most valuable running back."
        )
    line = f"{now}, by the tool's values. {then}"
    unread = unread_line(worths.unread_week)
    return line if unread is None else f"{line} {unread}"


TodayCells = tuple[str, str, str, str, str]


def today_cells(graded: GradedPick, worth: PickWorth, *, mark_trades: bool = False) -> TodayCells:
    """One pick on draft day against today as the cells of a row, in the order of
    `TODAY_COLUMNS`."""
    pick, player = label(graded, mark_trades=mark_trades), describe(graded)
    then = "kept" if graded.pick.keeper else ("" if worth.then is None else f"{worth.then:.2f}")
    now = NOT_VALUED if worth.now is None else f"{worth.now:.2f}"
    change = "" if worth.change is None else f"{worth.change:+.2f}"
    return (pick, player, then, now, change)


def today_rows(review: DraftReview) -> list[TodayCells]:
    """The owner's picks on draft day against today, in the order they were made."""
    return [today_cells(graded, worth, mark_trades=True) for graded, worth in _worths(review)]


def _today_header() -> str:
    pick, player, then, now, change = TODAY_COLUMNS
    return f"  {pick:<7}{player:<{PLAYER_WIDTH}}{then:>12}{now:>16}{change:>10}"


TODAY_HEADER = _today_header()


def today_row(cells: TodayCells) -> str:
    pick, player, then, now, change = cells
    return f"  {pick:<7}{player:<{PLAYER_WIDTH}}{then:>12}{now:>16}{change:>10}"


def keeper_note(team: TeamDrafts) -> str | None:
    """That a keeper or dynasty league's picks can be worth more than this season, and
    whether draft day against today counts that. None in any other league."""
    if team.entry.league.settings.type not in KEEPER_TYPES:
        return None
    later = any(review.worths is not None and review.worths.counts_later for review in team.drafts)
    return LATER_KEEPER_NOTE if later else KEEPER_NOTE


def describe_alternative(alternative: Alternative, more: int) -> str:
    """The best player still on the board, and how many others also scored more."""
    player = alternative.player
    if alternative.round is None or alternative.slot is None:
        where = "not drafted"
    else:
        where = f"picked {alternative.round}.{alternative.slot:02d}"
    others = f", and {counted(more, 'other')} scored more too" if more else ""
    return f"{player.name} {player.points:.2f}, {where}{others}"


# A pick's cells, in the order of `PICK_COLUMNS`.
PickCells = tuple[str, str, str, str, str, str, str]


def pick_cells(graded: GradedPick, *, mark_trades: bool = False) -> PickCells:
    """One pick as the cells of a row, in the order of `PICK_COLUMNS`.

    A pick with no statistics, or one kept from last season, says so in the last cell.
    """
    pick, player = label(graded, mark_trades=mark_trades), describe(graded)
    outcome = graded.pick.outcome
    if outcome is None:
        return (pick, player, "", "", "", "", NO_STATISTICS)
    points, games = f"{outcome.points:.2f}", str(outcome.games)
    if graded.pick.keeper:
        return (pick, player, points, games, "", "", KEPT)
    rate, against = "", ""
    margin = graded.against_rate
    if graded.going_rate is not None and margin is not None:
        rate, against = f"{graded.going_rate:.2f}", f"{margin:+.2f}"
    if graded.best_available is None:
        best = "nobody scored more"
    else:
        best = describe_alternative(graded.best_available, graded.outscored_by - 1)
    return (pick, player, points, games, rate, against, best)


def pick_row(graded: GradedPick, *, mark_trades: bool = False) -> str:
    """One pick as a row of the table."""
    pick, player, points, games, rate, against, best = pick_cells(graded, mark_trades=mark_trades)
    start = f"  {pick:<7}{player:<{PLAYER_WIDTH}}"
    if graded.pick.outcome is None:
        return f"{start}{best}"
    figures = f"{points:>9}{games:>7}"
    if graded.pick.keeper:
        return f"{start}{figures}  {best}"
    return f"{start}{figures}{rate:>12}{against:>12}  {best}"


def traded_for_note(review: DraftReview) -> str | None:
    """What the mark on a pick means, when a pick of the team's has it."""
    return TRADED_FOR_NOTE if any(graded.pick.traded_from for graded in review.picks) else None


def _text_draft(review: DraftReview) -> list[str]:
    lines = [f"  {line}" for line in summary_lines(review)]
    if review.picks:
        lines += ["", HEADER, *(pick_row(pick, mark_trades=True) for pick in review.picks)]
        note = traded_for_note(review)
        if note:
            lines.append(f"  {note}")
    if review.traded_away:
        lines += ["", f"  {TRADED_AWAY_TITLE}", HEADER]
        lines += [pick_row(pick) for pick in review.traded_away]
    rows = today_rows(review)
    if rows and review.worths is not None:
        lines += ["", f"  {TODAY_TITLE}", f"  {today_basis(review.worths)}", TODAY_HEADER]
        lines += [today_row(cells) for cells in rows]
    return lines


def team_lines(team: TeamDrafts) -> list[str]:
    """What is said of a league's drafts above them: from when nothing is graded, if from
    before the review's last week."""
    ended = ended_line(team.last_week)
    return [ended] if ended else []


def _text_team(team: TeamDrafts) -> str:
    entry = team.entry
    name = f": {entry.lineup.team_name}" if entry.lineup else ""
    lines = [f"{entry.league.name} ({entry.league.season}){name}"]
    if team.skipped is not None:
        return "\n".join([*lines, f"  {team.skipped}"])
    above = team_lines(team)
    lines += [f"  {line}" for line in above]
    for index, review in enumerate(team.drafts):
        if index or above:
            lines.append("")
        lines += _text_draft(review)
    closing = [note for note in (team.no_today, keeper_note(team)) if note]
    lines += [line for note in closing for line in ("", f"  {note}")]
    return "\n".join(lines)


def render_text(report: DraftsReview) -> str:
    """The review for the terminal."""
    header = f"{title(report)}\n{graded_line(report.weeks, report.gaps)}"
    sections = [_text_team(team) for team in report.teams]
    notes = "\n".join((*NOTES, ATTRIBUTION))
    return "\n\n".join([header, *sections, notes])
