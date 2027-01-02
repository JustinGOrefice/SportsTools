"""The draft assistant's boards as text for the terminal (#333), and in the pieces the web
app's Draft page shows them in (#332).

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Mapping, Sequence

from sportstools.draft.board import Available, Turn, latest, players_by_id
from sportstools.draft.follow import (
    ALL_OVER,
    LATEST,
    NOTHING_TO_FOLLOW,
    WATCH_SECONDS,
    Board,
    DraftReport,
    LeagueDrafts,
)
from sportstools.draft.forecast import MOST_STARTERS
from sportstools.draft.forecast import POSITIONS as FORECAST
from sportstools.draft.preseason import (
    LITTLE,
    NEAR,
    OUT_KEEPS,
    RESERVE_KEEPS,
    RESERVE_LATER,
    Preseason,
    Unplayed,
)
from sportstools.lineup.report import describe
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.models import Draft, DraftPick, Player
from sportstools.values.report import (
    FIGURE_WIDTHS,
    NAME_WIDTH,
    REPLACEMENT_NOTE,
    UNSIGNED,
    cells,
    estimates_note,
    header,
    later_note,
    lead_lines,
    replacement_line,
    weights_line,
)
from sportstools.values.report import NOTES as VALUES_NOTES
from sportstools.values.worth import LeagueValues, PlayerValue
from sportstools.waivers.report import weeks_label

# Sleeper's number for a draft open to every player not on a roster.
EVERYONE = 0

# The status read as a draft stopped part-way, which docs.sleeper.com does not list.
PAUSED_DRAFT = "paused"

# The title of the column that says what a player adds to the owner's lineup, and its width.
ADDS_TITLE = "Adds"
ADDS_WIDTH = 8

# The width of the name and of each figure after it on a board ranked by the forecast, whose
# names say more: points and value, then in a dynasty league later value and total.
FORECAST_NAME_WIDTH = 50
FORECAST_WIDTHS = (7, 8, 9, 9)

BEST_TITLE = "Best still there"

# The titles of the owner's picks so far, and of the picks made last.
YOURS_TITLE = "Your picks"
LATEST_TITLE = "Latest picks"

NOBODY_LEFT = "No valued player is left."

LIMITED = (
    "Sleeper limits who can be drafted here, such as to rookies. The list is of every player "
    "not on a roster, so skip those your draft room does not have."
)


def rank_note(places: Places) -> str:
    """What ranks the players still there, with the values named as `places` names them, and
    how the two differ in the weeks they count."""
    return (
        f"The players still there are ranked by each league's values, as {places.values} "
        "gives them, but with every week up to the league's last counted, whether or not it can "
        "still bring your team first, second or third place."
    )


# As the command line reads it.
RANK_NOTE = rank_note(COMMANDS)

ADDS_NOTE = (
    "Adds is what your best lineup gains with a player over the weeks shown, from the players "
    "you have already: a slot nobody of yours can fill counts as one a replacement player "
    "fills, and a player who would only sit on your bench adds nothing."
)

NO_GUESS_NOTE = "Nothing here guesses who will still be there at your next pick."

# The mark after a player who goes by the forecast once the season has begun and is no rookie,
# whom his NFL pick marks.
FORECAST_MARK = "forecast"

# What goes over a board that lists any of the two.
FORECAST_LINE = (
    f"A player marked as a rookie or [{FORECAST_MARK}] has no game to go by yet, so his figures "
    "come from the preseason forecast."
)

UNPLAYED_NOTE = (
    "The values go by a player's games this season and last. One marked as a rookie or "
    f"[{FORECAST_MARK}] has none in the statistics, and nor has his NFL team this season, so he "
    "goes by the preseason forecast. The forecast takes in the games such players miss, and the "
    "values do not, so it is raised to what he is expected to score in a game he plays. He is "
    "left out of the replacement level, so nobody else's figures change for him. For rookies "
    "taken in the first 12 picks the forecast was out by 4.2 points a game on average, so read "
    "close values as even."
)

# For those who go by neither.
NO_GAME_NOTE = (
    "A player with no game in the statistics of this season or last, such as a rookie who has yet "
    "to play, has no value of his own. A quarterback, running back, receiver or tight end is "
    "ranked by the preseason forecast until his NFL team's first game of the season is in the "
    "statistics, and after that not until he plays. A kicker or a defender is not ranked until "
    "he plays."
)

# The same before the season, when only kickers and defenders are without one.
NO_FORECAST_NOTE = (
    "The forecast covers quarterbacks, running backs, receivers and tight ends, so a rookie "
    "kicker or defender has no value and is not ranked."
)

FORECAST_NOTE = (
    "The forecast is of this tool's own making. A player who has played goes by his points a "
    "game over the last three seasons, the latest counting most, with his share of the games, "
    "his age past 27, whether his team is new, and at QB, RB and TE his place on Sleeper's "
    "depth chart. A rookie goes by the pick he was taken with in the NFL draft, and the same "
    "chart. Kickers, defences and individual defenders go by the projections, which hold each "
    "kicker near the average one."
)

# What the check in `scripts/draft_forecast.py` found, on 2014 to 2025.
SURE_NOTE = (
    "It was checked on 2014 to 2025, each season forecast from the ones before it and the "
    "rosters and depth charts of its opening week. Players said to score 8 to 12 points a game "
    "were out by 3.5 on average, and rookies taken in the first 12 picks by 4.2, so read close "
    "values as even. It has not been compared with where others draft players."
)

INJURIES_NOTE = (
    "Each league's own scoring, starting slots and number of teams go in. An injury is shown "
    "beside a player, but not how long he will be out, so look into it yourself. In the last "
    f"{NEAR.days} days before the season a quarterback, running back, receiver or tight end who "
    f"is out, doubtful or suspended keeps {OUT_KEEPS:.0%} of his forecast as if he were fit, and "
    f"one on a reserve list {RESERVE_KEEPS:.0%}, as such players went on to score about that much "
    "of it. Before that he keeps all of it, and a hurt kicker or defender always does. Sleeper "
    "moves a player who is ruled out to the back of his team's depth chart, and he is forecast as "
    "if he were ahead of the lesser players right in front of him. So a starter with a team-mate "
    "forecast to score more can drop behind him, and a backup forecast to score more than the "
    "starter can rise. A kicker or a defence past those the league starts is listed after "
    "everyone else."
)

UNSIGNED_NOTE = (
    f"[{UNSIGNED}] marks a player with no NFL team. A quarterback, running back, receiver or "
    "tight end without one is forecast to score little, as few such players have. A kicker or "
    "an individual defender goes by his projection, as if he had a team."
)

UNKNOWN_PICKS_NOTE = (
    "[rookie, NFL pick not known] marks a rookie the table of NFL picks does not have yet. He "
    "counts as one nobody drafted, so if he was drafted he is worth more than he shows."
)


def forecast_later_note(seasons: int) -> str:
    """How a dynasty league's board counts the seasons after the one drafted for."""
    counted = "season" if seasons == 1 else f"{seasons} seasons"
    return (
        f"In a dynasty league, Later is what a player is expected to add over the replacement "
        f"player in the {counted} after this one, from what players with his forecast, age and "
        "position went on to add, rookies and veterans alike. In the drafts of 2014 to 2020 it "
        "ran too high for the players it put highest: by about 40% for quarterbacks, by 5% to "
        "20% for running backs and receivers, and by up to 40% for the few tight ends. Receivers "
        "taken in the first 12 NFL picks were said to add about 60% more than they did, or worse. "
        "A hurt player counts there as if he were fit, but in the last "
        f"{NEAR.days} days before the season a quarterback, running back, receiver or tight end "
        f"on a reserve list who would be forecast under {RESERVE_LATER[1]:.0f} points a game if "
        "he were fit, at half a point a catch, counts for less, and under "
        f"{RESERVE_LATER[0]:.0f} for nothing. "
        "Total is the two together, and the players are listed by it, but for those under "
        f"{LITTLE:.0f} points, who are listed by this season's points over the replacement "
        "player. This season counts nothing for a player who would not start in it, not less."
    )


# How those the forecast does not cover count after this season, in a dynasty league.
OTHERS_LATER_NOTE = (
    "A kicker's or an individual defender's Later is worked out as the league's values work it "
    "out: his points a game now, carried forward by how long players at his position last and "
    "how their scoring changes with age. A team defence has no age, so it counts this season only."
)


UNORDERED_NOTE = (
    "An auction draft, or any other whose picks go in no set order, is named and not followed."
)


def forecast_rank_note(season: int, places: Places) -> str:
    """What ranks the players still there before a season, and that the values differ."""
    return (
        f"Until the {season} season begins, the players still there are ranked by a forecast of "
        f"it. {capital(places.values)} and the trade analyzer still go by "
        "last season's games, so they give other figures."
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
    teams, rounds = draft.settings.teams, draft.settings.rounds
    # A dynasty league's yearly draft can be open to every player not on a roster.
    rookies = board.rookie and draft.settings.player_type != EVERYONE
    kind = "rookie draft" if rookies else "draft"
    shape = [draft.type or "unknown type"]
    if teams:
        shape.append(f"{teams} teams")
    if rounds:
        shape.append(f"{rounds} round{'' if rounds == 1 else 's'}")
    if board.rookie and not rookies:
        shape.append("every player not on a roster")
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


def _figure_line(row: Sequence[str], name_width: int, widths: Sequence[int]) -> str:
    name, *figures = row
    aligned = "".join(f"{figure:>{width}}" for figure, width in zip(figures, widths, strict=False))
    return f"{name:<{name_width}}{aligned}"


def _widths(league: LeagueDrafts, values: LeagueValues) -> tuple[int, list[int]]:
    """The width of the name, and of each figure after it."""
    if league.preseason is not None:
        shown = 4 if values.counts_later else 2
        return FORECAST_NAME_WIDTH, [*FORECAST_WIDTHS[:shown], ADDS_WIDTH]
    shown = 6 if values.counts_later else 3
    name_width = FORECAST_NAME_WIDTH if _unplayed_listed(league) else NAME_WIDTH
    return name_width, [*FIGURE_WIDTHS[:shown], ADDS_WIDTH]


def _unplayed_listed(league: LeagueDrafts) -> set[str]:
    """The players a league's boards list who go by the forecast though the season has begun."""
    return {
        found.value.player_id
        for board in league.boards
        if not board.over
        for found in board.available
        if found.value.player_id in league.unplayed.rates
    }


def _rookie_mark(player_id: str, known: Preseason | Unplayed) -> str | None:
    """The NFL pick a rookie was taken with, which his forecast rests on. None for anyone else."""
    if player_id in known.unknown:
        return "rookie, NFL pick not known"
    if player_id in known.rookies:
        pick = known.rookies[player_id]
        return "rookie, undrafted" if pick is None else f"rookie, NFL pick {pick}"
    return None


def _forecast_name(found: PlayerValue, preseason: Preseason) -> str:
    """A player on a board ranked by the forecast: a rookie is marked with his NFL pick, and a
    player with no NFL team as that."""
    mark = _rookie_mark(found.player_id, preseason)
    if mark is None and found.outlook.unsigned:
        mark = UNSIGNED
    name = describe(found.outlook)
    return name if mark is None else f"{name} [{mark}]"


def _own_cells(found: Available, values: LeagueValues, unplayed: Unplayed) -> list[str]:
    """A player on a board ranked by the league's own values, marked where he goes by the
    forecast."""
    player_id = found.value.player_id
    name, *figures = cells(found.value, values)
    if player_id in unplayed.rates:
        name += f" [{_rookie_mark(player_id, unplayed) or FORECAST_MARK}]"
    return [name, *figures]


def _forecast_cells(found: Available, values: LeagueValues, preseason: Preseason) -> list[str]:
    value = found.value
    row = [_forecast_name(value, preseason), f"{value.points:.1f}", f"{value.value:+.1f}"]
    if values.counts_later:
        row += ["-" if value.later is None else f"{value.later:+.1f}", f"{value.total:+.1f}"]
    return row


def best_table(
    board: Board, league: LeagueDrafts, player_title: str = "Player"
) -> tuple[list[str], list[list[str]]]:
    """The best players still there as a table: its header, with `player_title` over the
    players, and a row for each with his rank, his figures and what he adds."""
    values, preseason = league.values, league.preseason
    if values is None:
        return [], []
    titles = header(player_title, values)
    if preseason is not None:
        titles = [player_title, "Points", "Value"]
        titles += ["Later", "Total"] if values.counts_later else []
    rows = [
        [
            str(rank),
            *(
                _own_cells(found, values, league.unplayed)
                if preseason is None
                else _forecast_cells(found, values, preseason)
            ),
            f"{found.gain:+.1f}",
        ]
        for rank, found in enumerate(board.available, start=1)
    ]
    return ["", *titles, ADDS_TITLE], rows


def left_out_lines(board: Board) -> list[str]:
    """What goes under the best players still there: that there are none, how many rookies and
    veterans have no value, and that some of the players listed cannot be drafted here."""
    lines = [] if board.available else [NOBODY_LEFT]
    if board.unvalued:
        count = board.unvalued
        lines.append(
            f"Not ranked: {count} rookie{'' if count == 1 else 's'} who "
            f"{'has' if count == 1 else 'have'} yet to play, with no value."
        )
    if board.unvalued_veterans:
        count = board.unvalued_veterans
        lines.append(
            f"Not ranked: {count} veteran{'' if count == 1 else 's'} with no game in this "
            "season's statistics or last season's, so with no value."
        )
    if board.draft.settings.player_type not in (None, EVERYONE):
        lines.append(LIMITED)
    return lines


def _best_lines(board: Board, league: LeagueDrafts, values: LeagueValues) -> list[str]:
    name_width, widths = _widths(league, values)
    (_, *titles), rows = best_table(board, league, BEST_TITLE)
    lines = [f"{'':6}{_figure_line(titles, name_width, widths)}"]
    lines += [f"  {rank:>2}. {_figure_line(row, name_width, widths)}" for rank, *row in rows]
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
    return found if board.over else [*found, "", *_best_lines(board, league, values)]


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


def lead(league: LeagueDrafts) -> list[str]:
    """What a league's players are ranked by, over its drafts: the weeks and seasons counted,
    and the replacement player at each position."""
    values, preseason = league.values, league.preseason
    if values is None:
        return []
    if preseason is None:
        return [*lead_lines(values), *([FORECAST_LINE] if _unplayed_listed(league) else [])]
    covers = f"Forecast for {preseason.season}, {weeks_label(values.weeks)}"
    if values.later_cap:
        seasons = values.later_cap
        covers += f", and the {'season' if seasons == 1 else f'{seasons} seasons'} after it"
    lines = [f"{covers}, with {values.teams} teams.", replacement_line(values)]
    if not preseason.scheduled:
        lines.append(
            f"The byes of {preseason.season} are not known here, so one of the weeks is taken "
            "off every player for his team's."
        )
    beyond = _beyond(values)
    if beyond:
        lines.append(
            f"This league starts {beyond}, more than the forecast of later seasons was made for, "
            "so do not rely on Later there."
        )
    weighted = weights_line(values)
    return [*lines, weighted] if weighted else lines


def _beyond(values: LeagueValues) -> str:
    """The positions a dynasty league starts more players at than the later seasons were fitted
    for, each with how many it starts."""
    if not values.counts_later:
        return ""
    return " and ".join(
        f"{level.starters} at {position}"
        for position, most in MOST_STARTERS.items()
        if (level := values.replacements.get(position)) is not None and level.starters > most
    )


def league_text(league: LeagueDrafts, players: Mapping[str, Player]) -> str:
    """One league's drafts, as the terminal shows them."""
    lines = [_title(league)]
    if league.reason is not None:
        return "\n".join([*lines, f"  {league.reason}"])
    if league.values is not None and league.boards:
        lines += [f"  {line}" for line in lead(league)]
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


def _listed(leagues: Sequence[LeagueDrafts]) -> list[tuple[Preseason, PlayerValue]]:
    """Every player shown on a board ranked by the forecast, with what that board rests on."""
    return [
        (preseason, found.value)
        for league in leagues
        if (preseason := league.preseason) is not None
        for board in league.boards
        for found in board.available
    ]


def _forecast_notes(leagues: Sequence[LeagueDrafts], places: Places) -> list[str]:
    """The notes for the leagues whose boards are ranked by the forecast."""
    shown = [(league.values, league.preseason) for league in leagues]
    found = [
        forecast_rank_note(season, places)
        for season in sorted({one.season for _, one in shown if one is not None})
    ]
    if not found:
        return []
    found += [FORECAST_NOTE, SURE_NOTE, REPLACEMENT_NOTE, INJURIES_NOTE]
    caps = {values.later_cap for values, _ in shown if values is not None and values.later_cap}
    found += [forecast_later_note(cap) for cap in sorted(cap for cap in caps if cap is not None)]
    listed = _listed(leagues)
    if caps and any(value.outlook.position not in FORECAST for _, value in listed):
        found.append(OTHERS_LATER_NOTE)
    if any(value.outlook.unsigned for _, value in listed):
        found.append(UNSIGNED_NOTE)
    if any(value.player_id in one.unknown for one, value in listed):
        found.append(UNKNOWN_PICKS_NOTE)
    if any(board.unvalued for league in leagues for board in league.boards):
        found.append(NO_FORECAST_NOTE)
    return found


def _value_notes(leagues: Sequence[LeagueDrafts], places: Places) -> list[str]:
    """The notes for the leagues whose boards are ranked by their own values."""
    shown = [league.values for league in leagues if league.values is not None]
    if not shown:
        return []
    found = [rank_note(places), *VALUES_NOTES[:2]]
    caps = {values.later_cap for values in shown if values.counts_later}
    found += [later_note(cap) for cap in sorted(caps, key=lambda cap: (cap is not None, cap))]
    if any(_unplayed_listed(league) for league in leagues):
        found.append(UNPLAYED_NOTE)
    if any(_unplayed_listed(league) & league.unplayed.unknown for league in leagues):
        found.append(UNKNOWN_PICKS_NOTE)
    boards = [board for league in leagues for board in league.boards]
    if any(board.unvalued or board.unvalued_veterans for board in boards):
        found.append(NO_GAME_NOTE)
    return found


def notes(report: DraftReport, places: Places = COMMANDS) -> list[str]:
    """The notes the boards shown need, with the other tools named as `places` names them."""
    shown = [league for league in report.leagues if league.boards and league.values]
    unordered = any(league.unordered for league in report.leagues)
    if not shown:
        return [UNORDERED_NOTE] if unordered else []
    forecast = [league for league in shown if league.preseason is not None]
    own = [league for league in shown if league.preseason is None]
    found = [*_forecast_notes(forecast, places), *_value_notes(own, places)]
    found += [ADDS_NOTE, NO_GUESS_NOTE]
    if unordered:
        found.append(UNORDERED_NOTE)
    # The forecast has said how sure it is, and does not wait for the season's statistics. The
    # projections do, which kickers and defenders go by on any board.
    if own:
        found.append(estimates_note(places))
    projected = any(value.outlook.position not in FORECAST for _, value in _listed(forecast))
    return [*found, *report.season_notes] if own or projected else found


def render_text(report: DraftReport) -> str:
    """Every league's drafts, then the notes."""
    sections = [league_text(league, report.players) for league in report.leagues]
    found = notes(report)
    tail = [f"{chr(10).join(found)}\n{ATTRIBUTION}"] if found else []
    return "\n\n".join([*sections, *tail])


def render_boards(leagues: Sequence[LeagueDrafts], players: Mapping[str, Player]) -> str:
    """Some of a report's leagues, as `league_text` shows them, without the notes: for drafts
    read again that have changed."""
    return "\n\n".join(league_text(league, players) for league in leagues)
