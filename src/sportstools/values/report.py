"""Player values for the rest of the season, and after it, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.lineup.report import describe
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.values.curves import FITTED_SEASONS
from sportstools.values.worth import LeagueValues, PlayerValue
from sportstools.waivers.report import weeks_label

# How many of the league's most valuable players are listed, unless asked for another number.
DEFAULT_TOP = 20

NAME_WIDTH = 40

# Who has a player, as the list of the league's most valuable players says it.
YOURS = "yours"
FREE_AGENT = "free agent"
TAKEN = "on another team"

NOTES = (
    "A player's value is the expected points he scores over the weeks shown, minus what the "
    "replacement player at his position is expected to score. The replacement player is the "
    "best one the league leaves out of its lineups when every team fills every starting slot.",
    "Each league's own scoring, starting slots and number of teams go in. A week on a bye, "
    "or ruled out this week as out or doubtful, counts nothing; injured reserve counts "
    "nothing in any week. Team defences and individual defenders are not valued.",
    "These figures are estimates from the projections, which `sportstools backtest` checks "
    "against past seasons.",
)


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


def _ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:  # noqa: PLR2004 - 11th to 13th, not 11st to 13rd
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _holder(team: TeamValues, player_id: str) -> str:
    if player_id in team.mine:
        return YOURS
    return TAKEN if player_id in team.taken else FREE_AGENT


def _row(value: PlayerValue, later: bool) -> str:
    weeks = f"{value.weeks} wk"
    row = (
        f"{describe(value.outlook):<{NAME_WIDTH}}{value.points:>7.1f}{value.value:>+8.1f}{weeks:>7}"
    )
    if later:
        seasons = "-" if value.seasons is None else f"{value.seasons:.1f}"
        after = "-" if value.later is None else f"{value.later:+.1f}"
        # Wide enough for a later value of a thousand points or more.
        row += f"{seasons:>8}{after:>9}{value.total:>+9.1f}"
    return row


def _header(first: str, later: bool) -> str:
    header = f"{first:<{NAME_WIDTH}}{'Points':>7}{'Value':>8}{'Plays':>7}"
    return header + (f"{'Seasons':>8}{'Later':>9}{'Total':>9}" if later else "")


def _covers(values: LeagueValues) -> str:
    covers = f"Values for {weeks_label(values.weeks)}"
    if not values.counts_later:
        return covers
    if values.later_cap is None:
        return f"{covers} and the seasons after this one"
    cap = values.later_cap
    return f"{covers} and up to {cap} season{'' if cap == 1 else 's'} after this one"


def _replacement_line(values: LeagueValues) -> str:
    levels = [
        f"{position} {found.points:.1f} (the {_ordinal(found.rank)} best)"
        for position, found in sorted(values.replacements.items())
    ]
    return f"  Replacement level: {'; '.join(levels)}."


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
        f"  {_covers(values)}, with {values.teams} teams.",
        _replacement_line(values),
        "",
        f"{'':6}{_header('Your players', later)}",
    ]
    valued = {value.player_id: value for value in values.values}
    yours = [valued[player_id] for player_id in team.mine if player_id in valued]
    yours.sort(key=lambda value: (-value.total, value.outlook.name))
    lines += [f"{'':6}{_row(value, later)}" for value in yours]
    unvalued = sorted(player_id for player_id in team.mine if player_id not in valued)
    if unvalued:
        lines.append(
            f"{'':6}Not valued: {len(unvalued)} with no projection or no slot to start in."
        )
    best = f"The {report.top} most valuable in the league"
    lines += ["", f"{'':6}{_header(best, later)}"]
    for rank, value in enumerate(values.values[: report.top], start=1):
        lines.append(f"  {rank:>2}. {_row(value, later)}  {_holder(team, value.player_id)}")
    return "\n".join(lines)


def notes_for(report: ValuesReport) -> list[str]:
    """The notes, with how each kind of league among them counts the seasons ahead."""
    found = [team.values for team in report.teams if team.values is not None]
    caps = {values.later_cap for values in found if values.counts_later}
    notes = list(NOTES)
    if any(not values.counts_later for values in found):
        notes.insert(2, THIS_SEASON_NOTE)
    notes[2:2] = [later_note(cap) for cap in sorted(caps, key=lambda cap: (cap is not None, cap))]
    return notes


def render_text(report: ValuesReport) -> str:
    sections = [_text_team(team, report) for team in report.teams]
    notes = "\n".join(notes_for(report))
    return "\n\n".join([*sections, f"{notes}\n{ATTRIBUTION}"])
