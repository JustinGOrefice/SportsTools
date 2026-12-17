"""Player values for the rest of the season, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.lineup.report import describe
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup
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
    "The values only cover this season. A keeper or dynasty league's players can be worth "
    "more than they show.",
    "These figures are estimates from the projections, which `sportstools backtest` checks "
    "against past seasons.",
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


def _row(value: PlayerValue) -> str:
    weeks = f"{value.weeks} wk"
    return (
        f"{describe(value.outlook):<{NAME_WIDTH}}{value.points:>7.1f}{value.value:>+8.1f}{weeks:>7}"
    )


def _header(first: str) -> str:
    return f"{first:<{NAME_WIDTH}}{'Points':>7}{'Value':>8}{'Plays':>7}"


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
    lines = [
        title,
        f"  Values for {weeks_label(values.weeks)}, with {values.teams} teams.",
        _replacement_line(values),
        "",
        f"{'':6}{_header('Your players')}",
    ]
    valued = {value.player_id: value for value in values.values}
    yours = [valued[player_id] for player_id in team.mine if player_id in valued]
    yours.sort(key=lambda value: (-value.value, value.outlook.name))
    lines += [f"{'':6}{_row(value)}" for value in yours]
    unvalued = sorted(player_id for player_id in team.mine if player_id not in valued)
    if unvalued:
        lines.append(
            f"{'':6}Not valued: {len(unvalued)} with no projection or no slot to start in."
        )
    lines += ["", f"{'':6}{_header(f'The {report.top} most valuable in the league')}"]
    for rank, value in enumerate(values.values[: report.top], start=1):
        lines.append(f"  {rank:>2}. {_row(value)}  {_holder(team, value.player_id)}")
    return "\n".join(lines)


def render_text(report: ValuesReport) -> str:
    sections = [_text_team(team, report) for team in report.teams]
    notes = "\n".join(NOTES)
    return "\n\n".join([*sections, f"{notes}\n{ATTRIBUTION}"])
