"""Player values for the rest of the season, and after it, as text for the terminal, and
in the pieces the web app's Values tab shows them in.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from sportstools.lineup.guillotine import BEST_BALL_LATER
from sportstools.lineup.playoffs import Out
from sportstools.lineup.report import describe
from sportstools.places import COMMANDS, Places
from sportstools.projections.models import POSITIONS
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.values.ages import season_games
from sportstools.values.curves import FITTED_SEASONS
from sportstools.values.pick_report import (
    PICK_FIGURES,
    PICKS_NOTE,
    PICKS_TITLE,
    TABLE_NOTES,
    picks_lines,
    picks_table,
)
from sportstools.values.picks import TeamPicks, ordinal
from sportstools.values.worth import Ended, LeagueValues, PlayerValue
from sportstools.waivers.report import (
    no_game_in,
    rests_on_later_cuts,
    still_in_line,
    unread_line,
    weeks_label,
)

# How many of the league's most valuable players are listed, unless asked for another number.
DEFAULT_TOP = 20

NAME_WIDTH = 40

# The width of each figure after the player, in the terminal: points, value and the weeks he
# plays, then in a dynasty league his seasons, his later value and his total.
FIGURE_WIDTHS = (7, 8, 7, 8, 9, 9)

# The same once only the seasons after this one count: points a game, seasons, later value.
ENDED_WIDTHS = (10, 9, 9)

# The width of each figure after a rookie pick.
PICK_WIDTHS = (9, 9, 9)

# Who has a player, as the list of the league's most valuable players says it.
YOURS = "yours"
FREE_AGENT = "free agent"
TAKEN = "on another team"

# The mark after a player who counts at his rate with no NFL team.
UNSIGNED = "Unsigned"

# The title of the owner's players, and of the column that says who has each of the
# league's most valuable players, which the terminal leaves without one.
YOURS_TITLE = "Your players"
HOLDER_TITLE = "Roster"


# What a value is.
REPLACEMENT_NOTE = (
    "A player's value is the expected points he scores over the weeks shown, minus what the "
    "replacement player at his position is expected to score. The replacement player is the best "
    "one the league leaves out of its lineups when every team fills every starting slot."
)


def _notes(places: Places) -> tuple[str, ...]:
    """The notes, with the backtest named as `places` names it: a command, or a page."""
    return (
        REPLACEMENT_NOTE,
        "Each league's own scoring, starting slots and number of teams go in. A week on a bye, "
        "or ruled out this week as out or doubtful, counts nothing, and nor does this week once "
        "a player's game has kicked off. Injured reserve counts nothing until the first week a "
        "player may play again, and nothing in any week where the weekly rosters do not show when "
        "he went on it. One who is ruled out is set against the replacement player only from the "
        "first week he may play, or on injured reserve at the chance that he is back by each week, "
        "so his value is not his points less the level shown. A team defence has no age, so in a "
        "dynasty league it counts this season only.",
        estimates_note(places),
    )


def estimates_note(places: Places) -> str:
    """That the figures are estimates, and where the projections behind them are checked."""
    return (
        f"These figures are estimates from the projections, which {places.backtest} checks "
        "against past seasons."
    )


# As the command line reads them.
NOTES = _notes(COMMANDS)


# Shown when a league's values only cover this season.
THIS_SEASON_NOTE = (
    "Outside a dynasty league the values only cover this season, so a keeper league's "
    "players can be worth more than they show."
)


# What the replacement player is, for a report whose values count no week, in place of the
# first two notes.
ENDED_HOW = (
    "The replacement player is the best one the league leaves out of its lineups when every "
    "team fills every starting slot. Each league's own scoring, starting slots and number of "
    "teams go in. A team defence has no age, so it has no later seasons to count."
)

# How a player with no NFL team counts between seasons, where one does.
UNSIGNED_NOTE = (
    f"[{UNSIGNED}] marks a player with no NFL team. In a dynasty league he counts at his "
    "points a game until the next season begins, in case he is signed. Sleeper does not say "
    "who has retired, so check him yourself. One who played no game in the last season either "
    "has no value."
)

# How a rookie who has yet to play counts, where one does.
DRAFTED_NOTE = (
    "[pick 2026 1.04] marks a rookie taken with that pick of the league's rookie draft who has "
    "yet to play an NFL game. He has no points a game to carry forward, so his Later is what "
    "the pick is worth, as a rookie pick's Later is, and Seasons is not counted. Once he plays "
    "a game he is valued from his points a game, as any other player is."
)

# How a player on injured reserve counts, where one does from the week he may return.
BACK_NOTE = (
    "[IR, week 15: 38%] marks a player on injured reserve who may play again from week 15. "
    "Since 2022 a player on injured reserve has to miss four of his team's games. No "
    "documented source says when he will be back, so each week from then counts his "
    "projection times the chance that he has come back by it, from how often players on "
    "injured reserve came back in 2022 to 2024: 38% is his chance to be back by the last "
    "week shown. The replacement player's points in each week count at the same chance, since a "
    "team starts somebody else until he is back. His later seasons go by his projection in full."
)

# How a player's points a game are carried through the seasons after this one.
_CARRIED = (
    "carried forward a season at a time by how players at his position and age scored the "
    f"next season, from {FITTED_SEASONS[0]} to {FITTED_SEASONS[1]}, times the chance that he "
    "is still playing. A season counts the points a game he adds on average, going by how far "
    "from that past players scored, or for a kicker by how far past kickers' projections moved, "
    "so one expected to score less than the replacement player still counts for the chance that "
    "he beats him. It counts them in the share of its games players at his position and age went "
    "on to play, and later seasons are not discounted."
)
_NO_AGE = "A player Sleeper gives no birth date or age, or one under 18, has no later value."


def seasons_label(ended: int, cap: int | None) -> str:
    """The seasons counted once the season `ended` is over: every one after it, or as many
    as the cap."""
    first = ended + 1
    if cap is None:
        return f"the seasons from {first} on"
    return f"the {first} season" if cap == 1 else f"the {first} to {ended + cap} seasons"


def kept_line(ended: int) -> str:
    """What the page that lists the leagues says of those with no week left to look at."""
    return (
        f"With no week of {ended} left, a dynasty league's values and trades count "
        f"{seasons_label(ended, None)}:"
    )


def ended_note(ended: Ended, cap: int | None) -> str:
    """How a dynasty league's values count the seasons to come once its own is over, or once no
    week left of it counts for your team."""
    if ended.out is not None:
        when = f"Where your team in a dynasty league {ended.out}"
        rate = "is projected to score in a game he plays, on average over the weeks left"
        following = "after this one"
    else:
        when = f"Where a dynasty league's {ended.season} season is over"
        rate = f"scores in an average game, from his games before week {ended.week}"
        following = "from here"
        if ended.week > season_games(ended.season):
            rate += (
                ", because many starters are rested in the season's last week. That week's games "
                "count again from the next season's week 1"
            )
    return (
        f"{when}, the values count {seasons_label(ended.season, cap)} and nothing of "
        f"{ended.season}. Per game is what a player {rate}. Seasons is how many seasons he is "
        f"expected to play {following}, from how long players at his position and age kept "
        "playing. Later is what he is expected to add over the replacement player in the "
        f"seasons counted: his points a game, {_CARRIED} {_NO_AGE}"
    )


def nothing_left(out: Out) -> str:
    """Why there are no values for a team with no week left that counts, outside a dynasty
    league."""
    return f"Your team {out}, so nothing is left this season for a player to be worth."


def idle_line(values: LeagueValues) -> str | None:
    """That the weeks left in which your team has no game in its league's playoffs, such as one
    of its bye, are not counted. None where there is none."""
    if not values.idle:
        return None
    return (
        f"Your team has {no_game_in(values.idle)}, so nobody's points then are counted, and a "
        "value is what a player is worth to you."
    )


def begun_line(values: LeagueValues) -> str | None:
    """That this week counts only for the players whose game is still to kick off, once one has,
    or for nobody once every game has. None before then."""
    week = values.begun
    if week is None:
        return None
    if week not in values.weeks:
        return f"Every game of week {week} has kicked off, so it is not counted."
    line = f"Week {week} counts only for players whose game has not kicked off."
    if values.weeks == (week,):
        return f"{line} One who has played is worth nothing more this season."
    return (
        f"{line} One who has played is set against the replacement player over the weeks after it."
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
        f"now, {_CARRIED} Total is the two values together, and the players are listed by it. "
        f"{_NO_AGE}"
    )


@dataclass(frozen=True)
class TeamValues:
    entry: LeagueLineup
    # None when the user has no team in the league, or when nothing is left to count, which
    # `over` says.
    values: LeagueValues | None
    # The ids of the players on the user's team, and on any team in the league.
    mine: frozenset[str] = frozenset()
    taken: frozenset[str] = frozenset()
    # Why nothing is left to count: the league's season is over, or no week left of it counts for
    # the team, and the league has none after it.
    over: str | None = None
    # This week's outlooks, by player id, which say why a player has no value. Empty once no
    # week is left to count.
    outlooks: Mapping[str, PlayerOutlook] = field(default_factory=dict)
    # The owner's rookie picks. None outside a dynasty league, where no pick counts.
    picks: TeamPicks | None = None


@dataclass(frozen=True)
class ValuesReport:
    season: int
    # None once the regular season is over.
    week: int | None
    teams: Sequence[TeamValues]
    top: int = DEFAULT_TOP
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def holder(team: TeamValues, player_id: str) -> str:
    """Who has a player: the owner, another team, or nobody."""
    if player_id in team.mine:
        return YOURS
    return TAKEN if player_id in team.taken else FREE_AGENT


def named(player: PlayerOutlook) -> str:
    """A player as the other reports name him, marked when he counts with no NFL team."""
    return f"{describe(player)} [{UNSIGNED}]" if player.unsigned else describe(player)


def header(first: str, values: LeagueValues) -> list[str]:
    """The titles of a player's value and figures, after `first`, the player's own."""
    if values.ended is not None:
        return [first, "Per game", "Seasons", "Later"]
    later = ("Seasons", "Later", "Total") if values.counts_later else ()
    return [first, "Points", "Value", "Plays", *later]


def valued_name(value: PlayerValue) -> str:
    """A player as the values name him: marked with his rookie pick where its worth is his
    later value, and with the week he may play again and his chance to be back by the last
    week where he is on injured reserve."""
    outlook = value.outlook
    if value.back is not None:
        # In place of his status alone: "[IR, week 15: 38%]".
        back = f"week {value.back.earliest}: {value.back.chance:.0%}"
        outlook = replace(outlook, injury_status=f"{outlook.injury_status or 'IR'}, {back}")
    name = named(outlook)
    return f"{name} [pick {value.drafted}]" if value.drafted is not None else name


def cells(value: PlayerValue, values: LeagueValues) -> list[str]:
    """A player and his figures, as text, under the titles `header` gives: "-" for a later
    value he has none of, or seasons not counted."""
    seasons = "-" if value.seasons is None else f"{value.seasons:.1f}"
    later = "-" if value.later is None else f"{value.later:+.1f}"
    name = valued_name(value)
    if values.ended is not None:
        return [name, f"{value.rate:.1f}", seasons, later]
    found = [name, f"{value.points:.1f}", f"{value.value:+.1f}"]
    found.append(f"{value.weeks} wk")
    return [*found, seasons, later, f"{value.total:+.1f}"] if values.counts_later else found


def _line(row: Sequence[str], values: LeagueValues) -> str:
    """A row of the terminal's table of players: the name, then the figures lined up right,
    wide enough for a later value of a thousand points or more."""
    return _aligned(row, FIGURE_WIDTHS if values.ended is None else ENDED_WIDTHS)


def _aligned(row: Sequence[str], widths: Sequence[int]) -> str:
    name, *figures = row
    aligned = "".join(f"{figure:>{width}}" for figure, width in zip(figures, widths, strict=False))
    return f"{name:<{NAME_WIDTH}}{aligned}"


def covers_line(values: LeagueValues) -> str:
    """Which weeks and seasons the values cover, and how many teams the league has: in a
    league that cuts a team each week, how many are left."""
    if values.ended is not None:
        season, out = values.ended.season, values.ended.out
        why = f"This league's {season} season is over, so nothing of it counts."
        if out is not None:
            why = f"Your team {out}, so nothing of {season} counts."
        seasons = seasons_label(season, values.later_cap)
        return f"Values for {seasons}, with {values.teams} teams. {why}"
    covers = f"Values for {weeks_label(values.weeks, values.idle)}"
    if values.counts_later and values.later_cap is None:
        covers += " and the seasons after this one"
    elif values.counts_later and values.later_cap is not None:
        cap = values.later_cap
        covers += f" and up to {cap} season{'' if cap == 1 else 's'} after this one"
    teams = f"the {values.teams} teams left" if values.teams_left else f"{values.teams} teams"
    return f"{covers}, with {teams}."


def replacement_line(values: LeagueValues) -> str:
    """The replacement player's points at each position, and where he ranks at it: over the
    weeks, or a game when no week counts. Once a game of this week has kicked off they are those
    for the players yet to play, as `begun_line` says of the rest."""
    levels = [
        f"{position} {found.points:.1f} (the {ordinal(found.rank)} best)"
        for position, found in sorted(values.replacements.items())
    ]
    unit = "" if values.ended is None else ", in points a game"
    if values.begun in values.weeks:
        unit = " for players yet to play"
    return f"Replacement level{unit}: {'; '.join(levels)}."


def weights_line(values: LeagueValues, *, best_ball: bool = False) -> str | None:
    """How the weeks after the next cut's count, in a league that cuts a team each week, and
    that every player counts so, then in a `best_ball` league what the chances rest on, where
    a week turns on a cut after the next one. Where Sleeper did not give the matchups the chances
    rest on, that each of them counts in full. None in any other league."""
    line = still_in_line(values.weights, values.weeks)
    if line is None:
        return unread_line(values.unread_week)
    line += " Every player counts at your team's chance, so a value is what he is worth to you."
    later = best_ball and rests_on_later_cuts(values.weights, values.weeks)
    return f"{line} {BEST_BALL_LATER}" if later else line


def lead_lines(values: LeagueValues, *, best_ball: bool = False) -> list[str]:
    """What the values cover, and why they leave a week out where they do, the replacement
    player at each position, and in a league that cuts a team each week how its later weeks
    count, as `weights_line` says, which `best_ball` says the league is."""
    lines = (
        covers_line(values),
        idle_line(values),
        begun_line(values),
        replacement_line(values),
        weights_line(values, best_ball=best_ball),
    )
    return [line for line in lines if line is not None]


def yours(team: TeamValues, values: LeagueValues) -> list[PlayerValue]:
    """The owner's players that have a value, the most valuable first."""
    valued = {value.player_id: value for value in values.values}
    found = [valued[player_id] for player_id in team.mine if player_id in valued]
    return sorted(found, key=lambda value: (-value.total, value.outlook.name))


def unvalued_line(team: TeamValues, values: LeagueValues) -> str | None:
    """How many of the owner's players have no value, or None when all have one."""
    valued = {value.player_id for value in values.values}
    unvalued = team.mine - valued
    if not unvalued:
        return None
    why = why_unvalued(values.ended, [team.outlooks.get(player_id) for player_id in unvalued])
    return f"Not valued: {len(unvalued)} with {why}."


def why_unvalued(ended: Ended | None, left_out: Sequence[PlayerOutlook | None]) -> str:
    """Why the players left out have no value, as in "2 with no projection": that they have no
    NFL team, where that is why, or that among the reasons where it is why for only some."""
    if ended is not None and ended.out is None:
        return (
            f"no games to go by, no slot to start in, or no NFL team and no game in {ended.season}"
        )
    reasons = [_teamless(outlook) for outlook in left_out]
    others = "no projection or no slot to start in"
    named = next((reason for reason in reasons if reason is not None), None)
    if named is None:
        return others
    return f"{named}, {others}" if None in reasons else named


def _teamless(outlook: PlayerOutlook | None) -> str | None:
    """That a player left out has no NFL team, where that is why he is. It is not for one who
    counts at his rate all the same, or whose position is never valued."""
    if outlook is None or not outlook.teamless or outlook.unsigned:
        return None
    if outlook.position not in POSITIONS:
        return None
    missed = "" if outlook.missed is None else f" and no game in {outlook.missed}"
    return f"no NFL team{missed}"


def yours_table(team: TeamValues, values: LeagueValues) -> tuple[list[str], list[list[str]]]:
    """The owner's players that have a value as a table: its header, and a row for each."""
    return header("Player", values), [cells(value, values) for value in yours(team, values)]


def best_title(values: LeagueValues, top: int) -> str:
    """The title of the league's most valuable players: as many as are listed."""
    return f"The {min(top, len(values.values))} most valuable in the league"


def best_table(
    team: TeamValues, values: LeagueValues, top: int
) -> tuple[list[str], list[list[str]]]:
    """The league's most valuable players as a table: its header, and a row for each with
    his rank, his figures and who has him."""
    rows = [
        [str(rank), *cells(value, values), holder(team, value.player_id)]
        for rank, value in enumerate(values.values[:top], start=1)
    ]
    return ["", *header("Player", values), HOLDER_TITLE], rows


def _pick_text(picks: TeamPicks) -> list[str]:
    """The owner's rookie picks, under a title of their own, and what they come to."""
    table = picks_table(picks)
    rows = [] if table is None else table[1]
    title = [PICKS_TITLE, *PICK_FIGURES] if rows else [PICKS_TITLE]
    shown = [_aligned(row, PICK_WIDTHS).rstrip() for row in (title, *rows)]
    return [f"{'':6}{line}" for line in (*shown, *picks_lines(picks))]


def _text_team(team: TeamValues, report: ValuesReport) -> str:
    entry, values = team.entry, team.values
    league = entry.league
    title = f"{league.name} ({league.season})"
    if entry.lineup is not None:
        title += f": {entry.lineup.team_name}"
    if values is None:
        return f"{title}\n  {team.over or 'You have no team in this league.'}"
    lines = [
        title,
        *(f"  {line}" for line in lead_lines(values, best_ball=bool(league.settings.best_ball))),
        "",
        f"{'':6}{_line(header(YOURS_TITLE, values), values)}",
    ]
    lines += [f"{'':6}{_line(cells(value, values), values)}" for value in yours(team, values)]
    unvalued = unvalued_line(team, values)
    if unvalued is not None:
        lines.append(f"{'':6}{unvalued}")
    if team.picks is not None:
        lines += ["", *_pick_text(team.picks)]
    lines += ["", f"{'':6}{_line(header(best_title(values, report.top), values), values)}"]
    for rank, value in enumerate(values.values[: report.top], start=1):
        row = _line(cells(value, values), values)
        lines.append(f"  {rank:>2}. {row}  {holder(team, value.player_id)}")
    return "\n".join(lines)


def notes_for(report: ValuesReport, places: Places) -> list[str]:
    """The notes, with how each kind of league among them counts the seasons ahead, and the
    backtest named as `places` names it."""
    found = [team.values for team in report.teams if team.values is not None]
    playing = [values for values in found if values.ended is None]
    caps = {values.later_cap for values in playing if values.counts_later}
    *how, estimates = _notes(places)
    notes = how if playing or not found else [ENDED_HOW]
    notes += [later_note(cap) for cap in sorted(caps, key=lambda cap: (cap is not None, cap))]
    if any(not values.counts_later for values in playing):
        notes.append(THIS_SEASON_NOTE)
    over = {values.ended: values.later_cap for values in found if values.ended is not None}
    notes += [ended_note(ended, cap) for ended, cap in over.items()]
    if any(value.outlook.unsigned for values in found for value in values.values):
        notes.append(UNSIGNED_NOTE)
    if any(value.drafted is not None for values in found for value in values.values):
        notes.append(DRAFTED_NOTE)
    if any(value.back is not None for values in found for value in values.values):
        notes.append(BACK_NOTE)
    if any(team.picks is not None and team.picks.values for team in report.teams):
        notes += TABLE_NOTES
    elif over:
        notes.append(PICKS_NOTE)
    return [*notes, estimates, *report.season_notes]


def render_text(report: ValuesReport) -> str:
    sections = [_text_team(team, report) for team in report.teams]
    notes = "\n".join(notes_for(report, COMMANDS))
    return "\n\n".join([*sections, f"{notes}\n{ATTRIBUTION}"])
