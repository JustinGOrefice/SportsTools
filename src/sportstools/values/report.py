"""Player values for the rest of the season, and after it, as text for the terminal, and
in the pieces the web app's Values tab shows them in.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.lineup.report import describe
from sportstools.places import COMMANDS, Places
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.values.curves import FITTED_SEASONS
from sportstools.values.worth import LeagueValues, PlayerValue
from sportstools.waivers.report import weeks_label

# How many of the league's most valuable players are listed, unless asked for another number.
DEFAULT_TOP = 20

NAME_WIDTH = 40

# The width of each figure after the player, in the terminal: points, value and the weeks he
# plays, then in a dynasty league his seasons, his later value and his total.
FIGURE_WIDTHS = (7, 8, 7, 8, 9, 9)

# Who has a player, as the list of the league's most valuable players says it.
YOURS = "yours"
FREE_AGENT = "free agent"
TAKEN = "on another team"

# The title of the owner's players, and of the column that says who has each of the
# league's most valuable players, which the terminal leaves without one.
YOURS_TITLE = "Your players"
HOLDER_TITLE = "Roster"


def _notes(places: Places) -> tuple[str, ...]:
    """The notes, with the backtest named as `places` names it: a command, or a page."""
    return (
        "A player's value is the expected points he scores over the weeks shown, minus what "
        "the replacement player at his position is expected to score. The replacement player "
        "is the best one the league leaves out of its lineups when every team fills every "
        "starting slot.",
        "Each league's own scoring, starting slots and number of teams go in. A week on a bye, "
        "or ruled out this week as out or doubtful, counts nothing; injured reserve counts "
        "nothing in any week. Team defences and individual defenders are not valued.",
        f"These figures are estimates from the projections, which {places.backtest} checks "
        "against past seasons.",
    )


# As the command line reads them.
NOTES = _notes(COMMANDS)


# Shown when a league's values only cover this season.
THIS_SEASON_NOTE = (
    "Outside a dynasty league the values only cover this season, so a keeper league's "
    "players can be worth more than they show."
)


def later_note(cap: int | None) -> str:
    """How a dynasty league's values count the seasons after this one."""
    counted = "for as long as he is projected to play"
    if cap is not None:
        counted = f"in at most the next {cap} season{'' if cap == 1 else 's'}"
    return (
        "In a dynasty league, Seasons is how many seasons a player is expected to play after "
        "this one, from how long players at his position and age kept playing, and Later is "
        f"what he is expected to add over the replacement player {counted}: his points a game "
        "now, carried forward a season at a time by how players at his position and age "
        f"scored the next season, from {FITTED_SEASONS[0]} to {FITTED_SEASONS[1]}, times the "
        "chance that he is still playing. A season counts only the points a game he adds, in "
        "the share of its games players at his position and age went on to play, and nothing "
        "if he would not start; later seasons are not discounted. Total is the two values "
        "together, and the players are listed by it. A player Sleeper gives no birth date or "
        "age, or one under 18, has no later value."
    )


@dataclass(frozen=True)
class TeamValues:
    entry: LeagueLineup
    # None when the user has no team in the league.
    values: LeagueValues | None
    # The ids of the players on the user's team, and on any team in the league.
    mine: frozenset[str] = frozenset()
    taken: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ValuesReport:
    season: int
    week: int
    teams: Sequence[TeamValues]
    top: int = DEFAULT_TOP
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def _ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:  # noqa: PLR2004 - 11th to 13th, not 11st to 13rd
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def holder(team: TeamValues, player_id: str) -> str:
    """Who has a player: the owner, another team, or nobody."""
    if player_id in team.mine:
        return YOURS
    return TAKEN if player_id in team.taken else FREE_AGENT


def header(first: str, later: bool) -> list[str]:
    """The titles of a player's value and figures, after `first`, the player's own."""
    return [first, "Points", "Value", "Plays", *(("Seasons", "Later", "Total") if later else ())]


def cells(value: PlayerValue, later: bool) -> list[str]:
    """A player and his figures, as text: in a dynasty league with his seasons, his later
    value and his total, and "-" for a later value he has none of."""
    found = [describe(value.outlook), f"{value.points:.1f}", f"{value.value:+.1f}"]
    found.append(f"{value.weeks} wk")
    if later:
        found.append("-" if value.seasons is None else f"{value.seasons:.1f}")
        found.append("-" if value.later is None else f"{value.later:+.1f}")
        found.append(f"{value.total:+.1f}")
    return found


def _line(row: Sequence[str]) -> str:
    """A row of the terminal's table: the name, then the figures lined up right, wide enough
    for a later value of a thousand points or more."""
    name, *figures = row
    aligned = "".join(
        f"{figure:>{width}}" for figure, width in zip(figures, FIGURE_WIDTHS, strict=False)
    )
    return f"{name:<{NAME_WIDTH}}{aligned}"


def covers_line(values: LeagueValues) -> str:
    """Which weeks and seasons the values cover, and how many teams the league has."""
    covers = f"Values for {weeks_label(values.weeks)}"
    if values.counts_later and values.later_cap is None:
        covers += " and the seasons after this one"
    elif values.counts_later and values.later_cap is not None:
        cap = values.later_cap
        covers += f" and up to {cap} season{'' if cap == 1 else 's'} after this one"
    return f"{covers}, with {values.teams} teams."


def replacement_line(values: LeagueValues) -> str:
    """The replacement player's points at each position, and where he ranks at it."""
    levels = [
        f"{position} {found.points:.1f} (the {_ordinal(found.rank)} best)"
        for position, found in sorted(values.replacements.items())
    ]
    return f"Replacement level: {'; '.join(levels)}."


def yours(team: TeamValues, values: LeagueValues) -> list[PlayerValue]:
    """The owner's players that have a value, the most valuable first."""
    valued = {value.player_id: value for value in values.values}
    found = [valued[player_id] for player_id in team.mine if player_id in valued]
    return sorted(found, key=lambda value: (-value.total, value.outlook.name))


def unvalued_line(team: TeamValues, values: LeagueValues) -> str | None:
    """How many of the owner's players have no value, or None when all have one."""
    valued = {value.player_id for value in values.values}
    unvalued = len(team.mine - valued)
    if not unvalued:
        return None
    return f"Not valued: {unvalued} with no projection or no slot to start in."


def yours_table(team: TeamValues, values: LeagueValues) -> tuple[list[str], list[list[str]]]:
    """The owner's players that have a value as a table: its header, and a row for each."""
    later = values.counts_later
    return header("Player", later), [cells(value, later) for value in yours(team, values)]


def best_title(values: LeagueValues, top: int) -> str:
    """The title of the league's most valuable players: as many as are listed."""
    return f"The {min(top, len(values.values))} most valuable in the league"


def best_table(
    team: TeamValues, values: LeagueValues, top: int
) -> tuple[list[str], list[list[str]]]:
    """The league's most valuable players as a table: its header, and a row for each with
    his rank, his figures and who has him."""
    later = values.counts_later
    rows = [
        [str(rank), *cells(value, later), holder(team, value.player_id)]
        for rank, value in enumerate(values.values[:top], start=1)
    ]
    return ["", *header("Player", later), HOLDER_TITLE], rows


def _text_team(team: TeamValues, report: ValuesReport) -> str:
    entry, values = team.entry, team.values
    title = f"{entry.league.name} ({entry.league.season})"
    if entry.lineup is not None:
        title += f": {entry.lineup.team_name}"
    if values is None:
        return f"{title}\n  You have no team in this league."
    later = values.counts_later
    lines = [
        title,
        f"  {covers_line(values)}",
        f"  {replacement_line(values)}",
        "",
        f"{'':6}{_line(header(YOURS_TITLE, later))}",
    ]
    lines += [f"{'':6}{_line(cells(value, later))}" for value in yours(team, values)]
    unvalued = unvalued_line(team, values)
    if unvalued is not None:
        lines.append(f"{'':6}{unvalued}")
    lines += ["", f"{'':6}{_line(header(best_title(values, report.top), later))}"]
    for rank, value in enumerate(values.values[: report.top], start=1):
        row = _line(cells(value, later))
        lines.append(f"  {rank:>2}. {row}  {holder(team, value.player_id)}")
    return "\n".join(lines)


def notes_for(report: ValuesReport, places: Places) -> list[str]:
    """The notes, with how each kind of league among them counts the seasons ahead, and the
    backtest named as `places` names it."""
    found = [team.values for team in report.teams if team.values is not None]
    caps = {values.later_cap for values in found if values.counts_later}
    notes = list(_notes(places))
    if any(not values.counts_later for values in found):
        notes.insert(2, THIS_SEASON_NOTE)
    notes[2:2] = [later_note(cap) for cap in sorted(caps, key=lambda cap: (cap is not None, cap))]
    return [*notes, *report.season_notes]


def render_text(report: ValuesReport) -> str:
    sections = [_text_team(team, report) for team in report.teams]
    notes = "\n".join(notes_for(report, COMMANDS))
    return "\n\n".join([*sections, f"{notes}\n{ATTRIBUTION}"])
