"""The draft assistant's boards as text for the terminal (#333), and in the pieces the web
app's Draft page shows them in (#332).

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Collection, Mapping, Sequence

from sportstools.draft.board import Turn, latest, players_by_id
from sportstools.draft.follow import (
    ALL_OVER,
    LATEST,
    NOTHING_TO_FOLLOW,
    WATCH_SECONDS,
    Board,
    DraftReport,
    LeagueDrafts,
)
from sportstools.lineup.report import describe
from sportstools.places import COMMANDS, Places
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.models import Draft, DraftPick, Player
from sportstools.values.report import (
    ENDED_HOW,
    ENDED_WIDTHS,
    FIGURE_WIDTHS,
    NAME_WIDTH,
    cells,
    estimates_note,
    header,
    later_note,
    lead_lines,
)
from sportstools.values.report import NOTES as VALUES_NOTES
from sportstools.values.worth import LeagueValues, PlayerValue

# The status read as a draft stopped part-way, which docs.sleeper.com does not list.
PAUSED_DRAFT = "paused"

# The title of the column that says what a player adds to the owner's lineup, and its width.
ADDS_TITLE = "Adds"
ADDS_WIDTH = 8

BEST_TITLE = "Best still there"

# The titles of the owner's picks so far, and of the picks made last.
YOURS_TITLE = "Your picks"
LATEST_TITLE = "Latest picks"

NOBODY_LEFT = "No valued player is left."


def rank_note(places: Places) -> str:
    """What ranks the players still there, with the values named as `places` names them."""
    return (
        f"The players still there are ranked by each league's values, as {places.values} "
        "gives them."
    )


# As the command line reads it.
RANK_NOTE = rank_note(COMMANDS)

ADDS_NOTE = (
    "Adds is what your best lineup gains with a player over the weeks shown, from the players "
    "you have already: a slot nobody of yours can fill counts as one a replacement player "
    "fills, and a player who would only sit on your bench adds nothing."
)

NO_GUESS_NOTE = "Nothing here guesses who will still be there at your next pick."

ROOKIES_NOTE = (
    "A rookie who has yet to play an NFL game has no projection, so he has no value and is "
    "not ranked. Issue #331 is to value him."
)

UNORDERED_NOTE = (
    "An auction draft, or any other whose picks go in no set order, is named and not followed."
)


def _label(number: int, teams: int | None) -> str:
    """A pick made, as drafters say it: "2.07", or its number when the teams are not known."""
    if not teams:
        return f"pick {number}"
    round_, place = divmod(number - 1, teams)
    return f"{round_ + 1}.{place + 1:02}"


def _picked(
    pick: DraftPick, valued: Mapping[str, PlayerValue], players: Mapping[str, Player]
) -> str:
    """The player a pick took, as the reports name him."""
    found = valued.get(pick.player_id)
    if found is not None:
        return describe(found.outlook)
    player = players.get(pick.player_id)
    if player is not None:
        details = ", ".join(part for part in (player.position, player.team) if part)
        return f"{player.name} ({details})" if details else player.name
    details = ", ".join(part for part in (pick.metadata.position, pick.metadata.team) if part)
    name = pick.metadata.name or pick.player_id
    return f"{name} ({details})" if details else name


def _kind(board: Board) -> str:
    draft = board.draft
    kind = "rookie draft" if board.rookie else "draft"
    teams, rounds = draft.settings.teams, draft.settings.rounds
    shape = [draft.type or "unknown type"]
    if teams:
        shape.append(f"{teams} teams")
    if rounds:
        shape.append(f"{rounds} round{'' if rounds == 1 else 's'}")
    name = f"The {draft.season} {kind}" if draft.season else f"The {kind}"
    return f"{name} ({', '.join(shape)})"


def status_line(board: Board) -> str:
    """Which draft it is, where it stands and how many of its picks are made."""
    made = len(board.picks)
    total = len(board.order) if board.order is not None else None
    of = f" of {total}" if total else ""
    if board.over:
        return f"{_kind(board)}: over, {made}{of} picks made."
    return f"{_kind(board)}: {_stage(board)}, {made}{of} picks made."


def _stage(board: Board) -> str:
    """Where a draft that is not over stands: paused, under way or not begun yet.

    docs.sleeper.com does not list a draft's statuses. A draft with a pick made has begun,
    whatever its status says, and one Sleeper lists as paused is said to be paused.
    """
    if board.draft.status == PAUSED_DRAFT:
        return "paused"
    return "under way" if board.picks or board.draft.has_begun else "not begun yet"


def _turn(turn: Turn, names: Mapping[int, str]) -> str:
    who = names.get(turn.roster_id, f"Team {turn.roster_id}") if turn.roster_id else "unknown"
    return f"pick {turn.label} ({turn.number} overall), {who}"


def on_the_clock(board: Board) -> bool:
    """Whether the pick being made now is the owner's."""
    return not board.over and board.clock is not None and board.clock.away == 0


def clock_lines(board: Board, league: LeagueDrafts) -> list[str]:
    """Whose pick it is and when the owner's next one is. None once the draft is over."""
    if board.over:
        return []
    if board.clock is None:
        return ["The order of picks is not known: Sleeper gives no number of teams or rounds."]
    lines = []
    if board.clock.now is not None:
        lines.append(f"On the clock: {_turn(board.clock.now, league.names)}.")
    yours = board.clock.yours
    if league.roster_id is None:
        lines.append("Your next pick is not known: Sleeper does not say which roster is yours.")
    elif yours is None:
        lines.append("You have no pick left in this draft.")
    elif on_the_clock(board):
        lines.append(f"Your pick: {yours.label} ({yours.number} overall). You are on the clock.")
    else:
        away = board.clock.away
        lines.append(
            f"Your next pick: {yours.label} ({yours.number} overall), "
            f"{away} pick{'' if away == 1 else 's'} away."
        )
    return lines


def _figure_line(row: Sequence[str], widths: Sequence[int]) -> str:
    name, *figures = row
    aligned = "".join(f"{figure:>{width}}" for figure, width in zip(figures, widths, strict=False))
    return f"{name:<{NAME_WIDTH}}{aligned}"


def _widths(values: LeagueValues) -> list[int]:
    if values.ended is not None:
        return list(ENDED_WIDTHS)
    shown = 6 if values.counts_later else 3
    return [*FIGURE_WIDTHS[:shown], ADDS_WIDTH]


def best_table(
    board: Board, values: LeagueValues, player_title: str = "Player"
) -> tuple[list[str], list[list[str]]]:
    """The best players still there as a table: its header, with `player_title` over the
    players, and a row for each with his rank, his figures and what he adds."""
    adds = [] if values.ended is not None else [ADDS_TITLE]
    rows = [
        [
            str(rank),
            *cells(found.value, values),
            *([] if found.gain is None else [f"{found.gain:+.1f}"]),
        ]
        for rank, found in enumerate(board.available, start=1)
    ]
    return ["", *header(player_title, values), *adds], rows


def left_out_lines(board: Board) -> list[str]:
    """What goes under the best players still there: that there are none, and how many rookies
    have no value."""
    lines = [] if board.available else [NOBODY_LEFT]
    if board.unvalued:
        count = board.unvalued
        lines.append(
            f"Not ranked: {count} rookie{'' if count == 1 else 's'} who "
            f"{'has' if count == 1 else 'have'} yet to play, with no value until #331."
        )
    return lines


def _best_lines(board: Board, values: LeagueValues) -> list[str]:
    widths = _widths(values)
    (_, *titles), rows = best_table(board, values, BEST_TITLE)
    lines = [f"{'':6}{_figure_line(titles, widths)}"]
    lines += [f"  {rank:>2}. {_figure_line(row, widths)}" for rank, *row in rows]
    return [*lines, *(f"{'':6}{line}" for line in left_out_lines(board))]


def your_picks(board: Board, league: LeagueDrafts, players: Mapping[str, Player]) -> list[str]:
    """Each pick the owner has made in the draft, in order: "1.02 Wire Wonder (WR, DET)"."""
    valued = {} if league.values is None else players_by_id(league.values)
    teams = board.draft.settings.teams
    return [
        f"{_label(pick.pick_no, teams)} {_picked(pick, valued, players)}" for pick in board.yours
    ]


def latest_picks(board: Board, league: LeagueDrafts, players: Mapping[str, Player]) -> list[str]:
    """The picks made last, the latest first, each with the team that made it."""
    valued = {} if league.values is None else players_by_id(league.values)
    teams = board.draft.settings.teams
    return [
        f"{_label(pick.pick_no, teams)} {_picked(pick, valued, players)}, "
        f"{league.names.get(pick.roster_id or 0, 'unknown')}"
        for pick in latest(board.picks, LATEST)
    ]


def _board_text(board: Board, league: LeagueDrafts, players: Mapping[str, Player]) -> list[str]:
    values = league.values
    if values is None:
        return []
    lines = [status_line(board), *clock_lines(board, league)]
    for title, made in (
        (YOURS_TITLE, your_picks(board, league, players)),
        (LATEST_TITLE, latest_picks(board, league, players)),
    ):
        if made:
            lines.append(f"{title}: {'; '.join(made)}.")
    found = [f"  {line}" for line in lines]
    return found if board.over else [*found, "", *_best_lines(board, values)]


def _title(league: LeagueDrafts) -> str:
    entry = league.entry
    title = f"{entry.league.name} ({entry.league.season})"
    return f"{title}: {entry.lineup.team_name}" if entry.lineup is not None else title


def unordered_lines(drafts: Sequence[Draft]) -> list[str]:
    """Each draft whose picks go in no set order, which is named and not followed."""
    found = []
    for draft in drafts:
        season = f"{draft.season} " if draft.season else ""
        kind = draft.type or "unknown"
        found.append(f"Not followed: the {season}{kind} draft, whose picks go in no set order.")
    return found


def league_text(league: LeagueDrafts, players: Mapping[str, Player]) -> str:
    """One league's drafts, as the terminal shows them."""
    lines = [_title(league)]
    if league.reason is not None:
        return "\n".join([*lines, f"  {league.reason}"])
    if league.values is not None and league.boards:
        lines += [f"  {line}" for line in lead_lines(league.values)]
    for board in league.boards:
        lines += ["", *_board_text(board, league, players)]
    lines += [f"  {line}" for line in unordered_lines(league.unordered)]
    return "\n".join(lines)


def following_line(report: DraftReport) -> str:
    """Whether the Draft page goes on reading the drafts, and how often."""
    if report.following:
        return (
            f"This page reads each draft again every {WATCH_SECONDS:.0f} seconds while it is on "
            "your screen, until every draft is over."
        )
    return ALL_OVER if any(league.boards for league in report.leagues) else NOTHING_TO_FOLLOW


def notes(report: DraftReport, places: Places = COMMANDS) -> list[str]:
    """The notes the boards shown need, with the other tools named as `places` names them."""
    shown = [league.values for league in report.leagues if league.boards and league.values]
    if not shown:
        return [UNORDERED_NOTE] if any(league.unordered for league in report.leagues) else []
    found = [rank_note(places)]
    playing = [values for values in shown if values.ended is None]
    if playing:
        found += [*VALUES_NOTES[:2], ADDS_NOTE]
    caps = {values.later_cap for values in playing if values.counts_later}
    found += [later_note(cap) for cap in sorted(caps, key=lambda cap: (cap is not None, cap))]
    if len(playing) < len(shown):
        found.append(ENDED_HOW)
    found.append(NO_GUESS_NOTE)
    if any(board.unvalued for league in report.leagues for board in league.boards):
        found.append(ROOKIES_NOTE)
    if any(league.unordered for league in report.leagues):
        found.append(UNORDERED_NOTE)
    return [*found, estimates_note(places), *report.season_notes]


def render_text(report: DraftReport) -> str:
    """Every league's drafts, then the notes."""
    sections = [league_text(league, report.players) for league in report.leagues]
    found = notes(report)
    tail = [f"{chr(10).join(found)}\n{ATTRIBUTION}"] if found else []
    return "\n\n".join([*sections, *tail])


def render_boards(report: DraftReport, draft_ids: Collection[str]) -> str:
    """The leagues with a draft in `draft_ids`, as `league_text` shows them, without the
    notes: for drafts read again that have changed."""
    return "\n\n".join(
        league_text(league, report.players)
        for league in report.leagues
        if any(board.draft.draft_id in draft_ids for board in league.boards)
    )
