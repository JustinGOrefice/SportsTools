"""The chance to win each league's championship, as text for the terminal.

Everything shown comes from the owner's leagues, other teams included, so the output is
real league data and belongs outside the repository.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sportstools.lineup.best_ball import RUNS as BEST_BALL_RUNS
from sportstools.lineup.confidence import DEFENCE_LINKS, FACING, SAME_GAME_LINK
from sportstools.lineup.guillotine import BEST_BALL_LATER, CUT
from sportstools.lineup.playoffs import FINAL_WEEK, MatchOdds, TitleOdds
from sportstools.lineup.race import RUNS, RaceOdds, Record, SeededTitle, seeds
from sportstools.lineup.report import percent
from sportstools.lineup.survival import Survival
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup

NAME_WIDTH = 40

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = (
    "Sleeper sets the lineup itself in a best-ball league, so the chance to win the title is "
    "left out."
)
NO_PLAYOFFS = "This league has no playoffs."


def guillotine_no_playoffs(last: int, *, over: bool) -> str:
    """Why a league that cuts a team each week has no chance at the title to give: it has no
    playoffs, and its last two teams play in week `last`, which can be after week 17 at one
    cut a week. They played there once its season is `over`."""
    lead = "This league cuts the lowest score each week, so it has no playoffs."
    if last > FINAL_WEEK:
        return (
            f"{lead} At one cut a week its last two teams would play after week {FINAL_WEEK}, "
            f"and no week after week {FINAL_WEEK} counts in a league without playoffs."
        )
    return f"{lead} Its last two teams {'played' if over else 'play'} in week {last}."


NO_BRACKET = "Sleeper has no playoff bracket for this league yet."
NOT_IN = "Your team is not in the playoff bracket."
NOT_IN_YET = "Your team is not in the playoff bracket as the standings stand now."
# Where Sleeper's bracket has yet to name its teams on a bye, so that yours may be one of them.
BYES_UNNAMED = (
    "Your team is in no match of the playoff bracket yet, and Sleeper does not say which teams "
    "have a bye."
)
OUT = "Your team is out of the running for the title."
YOU_WON = "Your team won the title."
# Where a team without a chance at the title to give stands, in a few words, for the digest's
# notification. None where that is not known. Any other such team is out of the running
# (`brief`).
STANDS: Mapping[str, str | None] = {
    YOU_WON: "title won",
    NOT_IN_YET: "outside the playoffs now",
    BYES_UNNAMED: None,
}
NO_TITLE_CHANCE = "no title chance"
TWO_WEEKS = "A round over two weeks goes to the team that scores more over both of them."
# Why a league that re-seeds its bracket after each round has no chance at the title.
RESEEDS = (
    "This league re-seeds its bracket after each round, and its bracket does not follow the "
    "standings by record and then points scored, so the chance to win the title is left out."
)
RESEEDS_DIVISIONS = (
    "This league re-seeds its bracket after each round and has divisions, and Sleeper does "
    "not document how they seed it, so the chance to win the title is left out."
)
RESEEDS_NO_SPOTS = (
    "This league re-seeds its bracket after each round, and Sleeper does not say how many "
    "teams make the playoffs, so the chance to win the title is left out."
)
RESEEDS_ROUNDS = (
    "This league re-seeds its bracket after each round, and its bracket's rounds do not pair "
    "the teams left in each, so the chance to win the title is left out."
)
# Where Sleeper's bracket names neither the teams of a later round nor where they come from,
# for a team that has not lost on the way to the title.
UNSOURCED = (
    "Sleeper's bracket does not say who plays in its later rounds, so the chance to win the "
    "title is left out."
)
# Why there is no chance at the title to give for a team that may still win it.
MAY_STILL_WIN = frozenset(
    {
        NO_BRACKET,
        BYES_UNNAMED,
        RESEEDS,
        RESEEDS_DIVISIONS,
        RESEEDS_NO_SPOTS,
        RESEEDS_ROUNDS,
        UNSOURCED,
    }
)
IN_FINAL = "You are in the final."
TABLE_LEAD = "Each team that can still win it, with its chance to reach the final and to win it:"
BRACKET_LEAD = "Each match on the way to the title:"
RESEEDED_BRACKET = (
    "This league re-seeds its bracket after each round: the best seed left plays the worst. "
    "The chances take in every way each round may end, and a match whose teams are not set "
    "yet is left out of the bracket."
)
# When the seeds cannot be read from the standings, only who is out and who won is told.
RESEEDED_UNFOLLOWED = (
    "This league re-seeds its bracket after each round, so a match whose teams are not set "
    "yet is left out of the bracket."
)
TABLE_HEADER = ("Team", "Final", "Title")

RACE_LEAD = "Each team's record and points, with its chance to make the playoffs:"
RACE_LEAD_BYE = "Each team's record and points, with its chance to make the playoffs and of a bye:"
RACE_HEADER = ("Team", "Record", "Points", "Playoffs")
RACE_HEADER_BYE = (*RACE_HEADER, "Bye")
LEFT_OUT = "so the chance to make the playoffs is left out."
RACE_DIVISIONS = (
    "This league has divisions, and Sleeper does not document how they seed its bracket, "
    f"{LEFT_OUT}"
)
RACE_NO_SPOTS = f"Sleeper does not say how many teams make the playoffs, {LEFT_OUT}"
RACE_UNEVEN = f"Sleeper's standings do not match the weeks played so far, {LEFT_OUT}"
RACE_SEEDS = (
    f"Sleeper's bracket does not follow the standings by record and then points scored, {LEFT_OUT}"
)


def race_no_games(week: int) -> str:
    return f"Sleeper does not pair every team in week {week}, {LEFT_OUT}"


# The words for a league that cuts the lowest score each week, where the chance to be the last
# team left takes the place of the chance at the title.
YOU_LAST = "Your team is the last one left: it has won the league."
LAST_TEAM_HEADER = ("Team", "Points")
# A week counted before Sleeper's week moves on to it, as after a cut, before the next week.
ADVISED_FIRST = (
    "Until Sleeper's week moves on to it, each team counts in it with the lineup the start/sit "
    "engine would set, as in the weeks after it."
)
LAST_TEAM_HOW = (
    "In a league that cuts the lowest score each week, the chance to survive the next cut is "
    "the one the matchup gives, worked out exactly outside a best-ball league. The weeks after "
    f"it are played out {RUNS:,} "
    "times from a fixed seed, cutting the lowest score each week, with a tie broken at random. "
    "The chance to be the last team left is the chance to survive the next cut times the share "
    "of the runs in which the team survives it that end with it as the last team. One team is "
    "taken to be cut each week. A later week counts every team, yours included, with the "
    "lineup the start/sit engine would set from its roster as it is now, with today's injury "
    "statuses, of which Out and Doubtful cover only the next week to be played, and the players "
    "a cut team leaves on waivers count for no team. A team is shown at 0% or 100% only when "
    "that is settled."
)


def best_ball_first(week: int) -> str:
    """How a best-ball league that cuts the lowest score each week counts the week of the next
    cut, `week`, as the matchup counts it: by each team's best lineup of the week, which leaves
    no exact chance to work out."""
    return (
        "Sleeper starts each team's highest-scoring lineup in a best-ball league, so the chance "
        f"to survive week {week}'s cut is not worked out exactly: each team's players are drawn "
        f"{BEST_BALL_RUNS:,} times from a fixed seed, as for the matchup, and each team scores "
        "its best lineup of the draws."
    )


def cut_to_make(week: int, next_week: int) -> str:
    """Why a league that cuts the lowest score each week has no chance to be the last team
    left to give in Sleeper's week, `week`, when it comes after the week of the next cut,
    `next_week`, which Sleeper has yet to make: one of the teams with players now will not
    play `week`, and the matchups say so too."""
    return (
        f"Sleeper has yet to make week {next_week}'s cut, so the teams left in week {week} are "
        "not known yet."
    )


_HOW = (
    "The chance to make the playoffs plays out the regular season's games left "
    f"{RUNS:,} times, with each team's score in a week as below, and ranks the teams by "
    "record, then by points scored, as Sleeper seeds its bracket. A team is shown at 0% or "
    "100% only when its wins alone settle it. Until the playoffs start, the chance to win the "
    "title is the chance through each bracket those runs seed, weighted by how often they "
    "seed it.",
    "The chance to win the title follows each team through the bracket. A match goes to the "
    "team that scores more over its round, and a team's score in a week is treated as the "
    "chance to win a matchup treats it: each starter's score spread normally around his "
    "projection, with two players in one game linked by the same setting as the start/sit "
    f"calls, which is {SAME_GAME_LINK:g}, or for a team defence by its own, the strongest "
    f"{DEFENCE_LINKS[(FACING, 'QB')]:g} with the quarterback it faces. Weeks and rounds are "
    "independent, so the chance "
    "through a bracket is worked out exactly, without a simulation.",
    "This week's lineups count as they are set now, with the points scored so far. In a later "
    "week every team, yours included, counts with the lineup the start/sit engine would set, "
    "with the injury statuses of today, of which Out and Doubtful cover only the next week to "
    "be played. A week of a round already played counts at Sleeper's points.",
    "A starter on a bye, without an NFL team, ruled out or without a projection, such as a "
    "player with no past games, counts as 0, for every team. One his NFL team let go after his "
    "game this week counts at his points in Sleeper.",
)


def _notes(places: Places, *, title: bool = True, last_team: bool = False) -> tuple[str, ...]:
    """The notes, with the backtest named as `places` names it: a command, or a page. How the
    chance at the title is worked out unless no league has one to give, `title` False, and how
    the chance to be the last team left is where a league has one, `last_team`."""
    return (
        *(_HOW if title else ()),
        *((LAST_TEAM_HOW,) if last_team else ()),
        f"These figures are estimates. {capital(places.backtest)} checks the start/sit calls "
        "against past seasons, and not this chance.",
    )


# The notes as the command line prints them.
NOTES = _notes(COMMANDS)


@dataclass(frozen=True)
class MatchScore:
    """A match's points so far: Sleeper's, over the weeks of its round that have started."""

    weeks: tuple[int, ...]
    # The points of the match's first team and of its second, as the bracket lists them.
    first: float
    second: float


@dataclass(frozen=True)
class PlayoffOutlook:
    """One league's playoffs, from the week it is now."""

    # The user's roster, and every team in the bracket by roster id.
    mine: int
    names: Mapping[int, str]
    odds: TitleOdds
    # The week the figures are from, and the league's first week of playoffs.
    week: int
    first_week: int
    # Before the playoffs, the chances through each bracket the regular season may end
    # with, in place of the bracket as it is now. None once the playoffs are set.
    seeded: SeededTitle | None = None
    # Each match's points so far, by match number, for the matches whose teams are set and
    # whose round has started.
    scores: Mapping[int, MatchScore] = field(default_factory=dict)
    # Whether the league re-seeds its bracket after each round in a way the path through
    # the bracket as drawn does not follow. Then who plays in a match whose teams are not
    # set waits on the round before, and the odds stand for its whole round.
    reseeds: bool = False
    # In a league that re-seeds, whether the odds follow the re-seeding. They do not when
    # the seeds cannot be read from the standings; then only who is out and who won the
    # title is told, and no team's chance.
    follows_reseeding: bool = True
    # Then too, whether your team, in no match of the bracket, may have a bye in it: Sleeper
    # may not name those teams until it sets the second round.
    may_have_bye: bool = False

    @property
    def in_bracket(self) -> bool:
        """Whether the user's team plays in any match of the bracket as it is now."""
        return any(self.mine in odds.playing for odds in self.odds.matches)


@dataclass(frozen=True)
class PlayoffRace:
    """The chance each team makes the playoffs, from the regular season's games left."""

    # The user's roster, and every team in the league by roster id.
    mine: int
    names: Mapping[int, str]
    records: Mapping[int, Record]
    odds: RaceOdds
    # How many teams make the playoffs, and the regular season's weeks still to play.
    spots: int
    weeks: tuple[int, ...]


@dataclass(frozen=True)
class LastTeam:
    """The chance to be the last team left, in a league that cuts the lowest score each week,
    in place of the chance at the title."""

    # Your team's roster id, and every team left by roster id, yours not among them once
    # Sleeper has cut it.
    mine: int
    names: Mapping[int, str]
    # Each team left's points so far, from Sleeper's standings.
    points: Mapping[int, float]
    # Sleeper's week, and the league's first week.
    week: int
    start: int
    # Each team's chance to play in each week to come and to be the last team left, from the
    # week of the next cut. None once one team is left: it has won the league.
    survival: Survival | None = None
    # Whether the league is best ball, so that the week of the next cut counts each team's best
    # lineup of the week, and the weeks after it the lineup the start/sit engine would set.
    best_ball: bool = False

    @property
    def cut(self) -> bool:
        """Whether Sleeper has cut your team."""
        return self.mine not in self.names

    @property
    def teams(self) -> int:
        """How many teams are left."""
        return len(self.names)

    @property
    def first(self) -> int:
        """The week of the next cut, which the chances are from."""
        return self.survival.weeks[0] if self.survival is not None else self.week

    @property
    def end(self) -> int:
        """The week the last two teams play, at one cut a week, which may be after week 17."""
        return self.first + self.teams - 2


@dataclass(frozen=True)
class TeamPlayoffs:
    entry: LeagueLineup
    outlook: PlayoffOutlook | None = None
    # Why there is no chance at the title to give. None when there is one, and when
    # `last_team` is given in its place.
    skipped: str | None = None
    # The chance to make the playoffs, while the regular season has games left.
    race: PlayoffRace | None = None
    # Why there is no chance to make the playoffs to give, when the season has games left.
    race_skipped: str | None = None
    # In a league that cuts the lowest score each week, the chance to be the last team left, in
    # place of `outlook`. None otherwise, and when `skipped` says why there is none.
    last_team: LastTeam | None = None


@dataclass(frozen=True)
class PlayoffsReport:
    season: int
    week: int
    generated: datetime
    teams: Sequence[TeamPlayoffs]
    # The note after the report's own: what the source of the projections does not know.
    source_note: str = ""
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def chance_text(chance: float) -> str:
    """A chance as a percentage. One that is certain either way says so, where `percent` hedges."""
    if chance in {0.0, 1.0}:
        return f"{chance:.0%}"
    return percent(chance)


def weeks_label(weeks: Sequence[int]) -> str:
    if len(weeks) == 1:
        return f"week {weeks[0]}"
    return f"weeks {', '.join(str(week) for week in weeks[:-1])} and {weeks[-1]}"


def match_label(outlook: PlayoffOutlook, odds: MatchOdds) -> str:
    """Which match it is, such as "the final, in week 17" or "round 1, in weeks 14 and 15"."""
    final = odds.match.number == outlook.odds.final.match.number
    name = "the final" if final else f"round {odds.match.round_number}"
    return f"{name}, in {weeks_label(odds.weeks)}"


def _name(outlook: PlayoffOutlook, team: int) -> str:
    """A team's name, the user's marked."""
    name = outlook.names.get(team, f"Team {team}")
    return name + (" (you)" if team == outlook.mine else "")


def _so_far(odds: MatchOdds, score: MatchScore, first: float, second: float) -> str:
    """The points so far, and in a round of two weeks which of them they are from."""
    text = f"{first:.2f} to {second:.2f} so far"
    return text if len(odds.weeks) == 1 else f"{text}, from {weeks_label(score.weeks)}"


def _opponents(outlook: PlayoffOutlook, odds: MatchOdds) -> str:
    """Who may meet the user in a match. With more than one, each with the chance of it."""
    found = sorted(odds.opponents(outlook.mine).items(), key=lambda item: (-item[1], item[0]))
    if len(found) == 1:
        return outlook.names[found[0][0]]
    return " or ".join(f"{outlook.names[team]} ({chance_text(chance)})" for team, chance in found)


def standing(outlook: PlayoffOutlook) -> float | str:
    """The user's chance at the title, or, when there is none to give, where the team stands in
    a sentence: it won the title, another team did, or it is out, not in the bracket or may
    have a bye in it.

    Before the playoffs the chance is over every seeding to come.
    """
    odds, mine = outlook.odds, outlook.mine
    if outlook.seeded is not None:
        return outlook.seeded.title.get(mine, 0.0) or OUT
    winner = odds.final.match.winner
    if winner is not None:
        return YOU_WON if winner == mine else f"{outlook.names[winner]} won the title."
    if not outlook.in_bracket:
        if outlook.may_have_bye:
            return BYES_UNNAMED
        return NOT_IN_YET if outlook.week < outlook.first_week else NOT_IN
    return odds.title(mine) if odds.alive(mine) else OUT


def _title_line(title: float, reach: str) -> str:
    return f"Chance to win the title: {chance_text(title)}. {reach}"


def headline(outlook: PlayoffOutlook) -> list[str]:
    """The user's chance at the title, and at the next match on the way."""
    title = standing(outlook)
    if isinstance(title, str):
        return [title]
    odds, mine = outlook.odds, outlook.mine
    if outlook.seeded is not None:
        # No match is named next: who plays whom waits on the regular season's games left.
        final = outlook.seeded.final.get(mine, 0.0)
        return [_title_line(title, f"Chance to reach the final: {chance_text(final)}.")]
    final = odds.reach_final(mine)
    reach = IN_FINAL if final == 1.0 else f"Chance to reach the final: {chance_text(final)}."
    lines = [_title_line(title, reach)]
    upcoming = odds.next_match(mine)
    # In a bracket that re-seeds, the next match is named once Sleeper has set its teams.
    if upcoming is not None and upcoming.whole_round:
        upcoming = None
    chance = upcoming.chance(mine) if upcoming else None
    if upcoming is not None and chance is not None and upcoming.opponents(mine):
        against = f"against {_opponents(outlook, upcoming)}"
        score = outlook.scores.get(upcoming.match.number)
        if score is not None:
            first = upcoming.match.team1 == mine
            ours, theirs = (score.first, score.second) if first else (score.second, score.first)
            against += f", {_so_far(upcoming, score, ours, theirs)}"
        lines.append(
            f"Next: {match_label(outlook, upcoming)}, {against}. "
            f"Chance to win it: {chance_text(chance)}."
        )
    return lines


def may_win(team: TeamPlayoffs) -> bool:
    """Whether your team may still win the title, as one on a playoff bye may: it has a chance,
    or the chance is left out for the way the league seeds its bracket, or as Sleeper has none
    yet or has yet to name its teams on a bye."""
    if team.outlook is None:
        return team.skipped in MAY_STILL_WIN
    title = standing(team.outlook)
    return not isinstance(title, str) or title in MAY_STILL_WIN


def brief(team: TeamPlayoffs) -> str | None:
    """The first line of `headline` in a few words, as the digest's notification has room for:
    the chance to win the title, or where the team stands without one. In a league that cuts
    the lowest score each week, `last_team_line` in a few words. None where there is nothing
    to say of either."""
    if team.outlook is not None:
        title = standing(team.outlook)
        if isinstance(title, str):
            return STANDS.get(title, NO_TITLE_CHANCE)
        return f"title {chance_text(title)}"
    last = team.last_team
    if last is None or not last_team_line(last):
        return None
    if last.survival is None or last.survival.last is None:
        return "league won"
    return f"last left {chance_text(last.survival.last[last.mine])}"


def table_rows(outlook: PlayoffOutlook) -> list[tuple[str, str, str]]:
    """Every team that can still win the title, with its chance to reach the final and win it.

    Each row is the team's name, the user's marked, and the two chances as text, in the
    order of `TABLE_HEADER`.
    """
    if outlook.seeded is not None:
        seeded = outlook.seeded
        found = [(team, seeded.final[team], seeded.title[team]) for team in seeded.contenders()]
    elif outlook.reseeds and not outlook.follows_reseeding:
        # The path through the bracket as drawn is not the one a re-seeded bracket takes.
        return []
    else:
        odds = outlook.odds
        found = [(team, odds.reach_final(team), odds.title(team)) for team in odds.contenders()]
    return [
        (
            outlook.names[team] + (" (you)" if team == outlook.mine else ""),
            chance_text(final),
            chance_text(title),
        )
        for team, final, title in found
    ]


def table(outlook: PlayoffOutlook) -> list[str]:
    """The rows of `table_rows` under their header, lined up for the terminal."""
    rows = table_rows(outlook)
    if not rows:
        return []
    return [
        f"{name:<{NAME_WIDTH}}{final:>7}{title:>7}" for name, final, title in [TABLE_HEADER, *rows]
    ]


def _side(outlook: PlayoffOutlook, side: Mapping[int, float]) -> str:
    """Who plays on one side of a match: the team, or each that may, the likeliest first."""
    found = sorted(side.items(), key=lambda item: (-item[1], item[0]))
    return " or ".join(_name(outlook, team) for team, _ in found)


def _set(side: Mapping[int, float]) -> bool:
    """Whether one side of a match is settled: a single team, certain to be there."""
    return len(side) == 1 and next(iter(side.values())) == 1.0


def _decided(outlook: PlayoffOutlook, odds: MatchOdds, label: str) -> str:
    match = odds.match
    winner = match.winner or 0
    loser = next((team for team in match.teams if team != winner), None)
    if loser is None:
        return f"{label}: {_name(outlook, winner)} went through without a game."
    line = f"{label}: {_name(outlook, winner)} beat {_name(outlook, loser)}"
    score = outlook.scores.get(match.number)
    if score is not None:
        won, lost = (
            (score.first, score.second) if match.team1 == winner else (score.second, score.first)
        )
        line += f", {won:.2f} to {lost:.2f}"
    return line + "."


def _match_line(outlook: PlayoffOutlook, odds: MatchOdds) -> str | None:
    """One match of the bracket in words, or None when it cannot be told."""
    label = match_label(outlook, odds)
    label = label[0].upper() + label[1:]
    if odds.decided:
        return _decided(outlook, odds, label)
    first, second = odds.sides
    if outlook.reseeds and not (_set(first) and _set(second)):
        return None
    if not first and not second:
        return None
    if not first or not second:
        return f"{label}: {_side(outlook, first or second)} goes through without a game."
    line = f"{label}: {_side(outlook, first)} against {_side(outlook, second)}"
    score = outlook.scores.get(odds.match.number)
    if score is not None:
        line += f", {_so_far(odds, score, score.first, score.second)}"
    winning = sorted(odds.winning.items(), key=lambda item: (-item[1], item[0]))
    chances = ", ".join(
        f"{_name(outlook, team)} {chance_text(chance)}" for team, chance in winning if chance > 0
    )
    return f"{line}. Chance to win it: {chances}."


def _unnamed(outlook: PlayoffOutlook) -> set[int]:
    """The matches still to be decided, by number, that Sleeper's bracket does not say who plays
    in: after the first round, a side names neither its team nor the match that team comes from,
    or names such a match. That side is unknown, and not a bye."""
    found: set[int] = set()
    for odds in outlook.odds.matches:
        match = odds.match
        if odds.decided or match.round_number == 1:
            continue
        sides = ((match.team1, match.team1_from), (match.team2, match.team2_from))
        if any(
            team is None and (source is None or source.winner in found) for team, source in sides
        ):
            found.add(match.number)
    return found


def bracket(outlook: PlayoffOutlook) -> list[str]:
    """Each match on the way to the title, with its result, its points so far and its chances.

    Every team's, so that the bracket can be followed once the user's team is out of it. A
    match Sleeper's bracket does not say who plays in is left out (`_unnamed`).
    Empty before the playoffs while the regular season's games left can still seed it.
    """
    if outlook.seeded is not None:
        return []
    unnamed = _unnamed(outlook)
    found = (
        _match_line(outlook, odds)
        for odds in outlook.odds.matches
        if odds.match.number not in unnamed
    )
    return [line for line in found if line is not None]


def race_headline(race: PlayoffRace) -> list[str]:
    """The user's chance to make the playoffs, and to have a bye, and how many teams do."""
    line = f"Chance to make the playoffs: {chance_text(race.odds.made[race.mine])}."
    # A bye out of the user's reach on wins alone goes unsaid.
    bye = race.odds.bye.get(race.mine, 0.0)
    if bye > 0:
        line += f" Chance of a first-round bye: {chance_text(bye)}."
    teams = len(race.records)
    after = f"{race.spots} of {teams} teams make it, after the games of {weeks_label(race.weeks)}."
    return [line, after]


def race_lead(race: PlayoffRace) -> str:
    return RACE_LEAD_BYE if race.odds.bye else RACE_LEAD


def race_header(race: PlayoffRace) -> tuple[str, ...]:
    return RACE_HEADER_BYE if race.odds.bye else RACE_HEADER


def race_rows(race: PlayoffRace) -> list[tuple[str, ...]]:
    """Every team, the likeliest to make the playoffs first, in the order of `race_header`.

    Each row is the team's name, the user's marked, its record and points as they stand,
    and its chances as text.
    """
    odds = race.odds
    place = {team: index for index, team in enumerate(seeds(race.records))}
    teams = sorted(
        race.records,
        key=lambda team: (-odds.made[team], -odds.bye.get(team, 0.0), place[team]),
    )
    rows: list[tuple[str, ...]] = []
    for team in teams:
        record = race.records[team]
        name = race.names[team] + (" (you)" if team == race.mine else "")
        row = (name, record.text, f"{record.points:.2f}", chance_text(odds.made[team]))
        rows.append((*row, chance_text(odds.bye[team])) if odds.bye else row)
    return rows


def race_table(race: PlayoffRace) -> list[str]:
    """The rows of `race_rows` under their header, lined up for the terminal."""
    widths = (8, 10, 10, 6)
    lines = []
    for name, *cells in [race_header(race), *race_rows(race)]:
        figures = "".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=False))
        lines.append(f"{name:<{NAME_WIDTH}}{figures}")
    return lines


def won(outlook: LastTeam) -> str:
    """Who has won a league that cuts the lowest score each week: the one team left."""
    winner = next(iter(outlook.names))
    if winner == outlook.mine:
        return YOU_LAST
    return f"{outlook.names[winner]} is the last team left: it has won the league."


def last_team_headline(outlook: LastTeam) -> list[str]:
    """Your chance to be the last team left and to survive the next cut, and how many teams
    are left and when the last two play. A team Sleeper has cut is told so, in place of its
    chances. Once one team is left, who has won the league."""
    lines = [CUT] if outlook.cut else []
    survival = outlook.survival
    if survival is None:
        return [*lines, won(outlook)]
    left = f"{outlook.teams} teams are left and one is cut each week"
    left += "." if survival.last is None else f", so the last two play in week {outlook.end}."
    if outlook.cut:
        return [*lines, left]
    mine = outlook.mine
    survive = f"Chance to survive week {outlook.first}'s cut: {chance_text(survival.first[mine])}."
    if survival.last is None:
        return [f"{survive} {left}"]
    return [
        f"Chance to be the last team left: {chance_text(survival.last[mine])}.",
        f"{survive} {left}",
    ]


def last_team_line(outlook: LastTeam) -> list[str]:
    """The digest's part for a league that cuts the lowest score each week: the chance to be
    the last team left, or that your team has won the league. Nothing for a team Sleeper has
    cut, whose line says so already, nor where the chance to be the last team left is left
    out, since the chance to survive the week's cut is the matchup's."""
    if outlook.cut or (outlook.survival is not None and outlook.survival.last is None):
        return []
    return last_team_headline(outlook)[:1]


def last_team_lead(outlook: LastTeam) -> str:
    """The line that leads into the table of the teams left."""
    lead = f"Each team left, with its points so far and its chance to survive week {outlook.first}"
    if outlook.survival is not None and outlook.survival.last is None:
        return f"{lead}'s cut:"
    return f"{lead}'s cut and to be the last team left:"


def last_team_header(outlook: LastTeam) -> tuple[str, ...]:
    header = (*LAST_TEAM_HEADER, f"Week {outlook.first}")
    if outlook.survival is not None and outlook.survival.last is None:
        return header
    return (*header, "Last left")


def last_team_rows(outlook: LastTeam) -> list[tuple[str, ...]]:
    """Every team left, the likeliest to be the last first, in the order of
    `last_team_header`: its name, yours marked, its points so far, and its chances to survive
    the next cut and to be the last team left as text. None once one team is left."""
    survival = outlook.survival
    if survival is None:
        return []
    last = survival.last or {}
    teams = sorted(
        outlook.names,
        key=lambda team: (
            -last.get(team, 0.0),
            -survival.first[team],
            -outlook.points.get(team, 0.0),
            team,
        ),
    )
    rows: list[tuple[str, ...]] = []
    for team in teams:
        name = outlook.names[team] + (" (you)" if team == outlook.mine else "")
        row = (name, f"{outlook.points.get(team, 0.0):.2f}", chance_text(survival.first[team]))
        rows.append(row if survival.last is None else (*row, chance_text(last[team])))
    return rows


def last_team_table(outlook: LastTeam) -> list[str]:
    """The rows of `last_team_rows` under their header, lined up for the terminal."""
    rows = last_team_rows(outlook)
    if not rows:
        return []
    widths = (10, 9, 11)
    lines = []
    for name, *cells in [last_team_header(outlook), *rows]:
        figures = "".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=False))
        lines.append(f"{name:<{NAME_WIDTH}}{figures}")
    return lines


def last_team_cautions(outlook: LastTeam) -> list[str]:
    """What the chance to be the last team left rests on or leaves out, for this league."""
    survival = outlook.survival
    if survival is None:
        return []
    lines = []
    first = outlook.first
    # A best-ball league counts the first week by each team's best lineup, whatever week it is.
    advised = "" if outlook.best_ball else f" {ADVISED_FIRST}"
    if first > outlook.week and outlook.week < outlook.start:
        lines.append(
            f"This league's first week is week {first}, and no team is cut before it, so the "
            f"chances are from that week.{advised}"
        )
    elif first > outlook.week:
        lines.append(
            f"Sleeper has made week {first - 1}'s cut, so the chances are from week {first}."
            f"{advised}"
        )
    if outlook.best_ball:
        lines.append(best_ball_first(first))
        # Only the chance to be the last team left turns on the cuts after the next one.
        if survival.last is not None and len(survival.weeks) > 1:
            lines.append(BEST_BALL_LATER)
    if survival.last is None:
        lines.append(
            f"At one cut a week the {outlook.teams} teams left would play after week "
            f"{FINAL_WEEK}, and no week after week {FINAL_WEEK} counts in a league without "
            "playoffs, so the chance to be the last team left is left out."
        )
    return lines


def cautions(outlook: PlayoffOutlook) -> list[str]:
    """What the figures for this league rest on, beyond the notes."""
    odds = outlook.odds
    if odds.final.decided:
        return []
    lines = []
    if outlook.seeded is not None:
        lines.append(
            f"The playoffs start in week {outlook.first_week}. The chance to win the title "
            "takes in every bracket the games before then may seed, each as often as the runs "
            "of those games seed it."
        )
    elif outlook.week < outlook.first_week:
        lines.append(
            f"The playoffs start in week {outlook.first_week}. The bracket is Sleeper's from the "
            "standings as they are, so the games before then can still change it."
        )
    if any(len(match.weeks) > 1 for match in odds.matches if not match.decided):
        lines.append(TWO_WEEKS)
    if outlook.reseeds:
        lines.append(RESEEDED_BRACKET if outlook.follows_reseeding else RESEEDED_UNFOLLOWED)
    return lines


def _text_last_team(title: str, outlook: LastTeam) -> str:
    """A league that cuts the lowest score each week: the chance to be the last team left."""
    lines = [title, *(f"  {line}" for line in last_team_headline(outlook))]
    rows = last_team_table(outlook)
    if rows:
        lines.append(f"  {last_team_lead(outlook)}")
        lines += [f"    {row}" for row in rows]
    lines += [f"  {line}" for line in last_team_cautions(outlook)]
    return "\n".join(lines)


def _text_team(team: TeamPlayoffs) -> str:
    league, lineup = team.entry.league, team.entry.lineup
    title = f"{league.name} ({league.season})"
    if lineup is not None:
        title += f": {lineup.team_name}"
    if team.last_team is not None:
        return _text_last_team(title, team.last_team)
    lines = [title]
    race = team.race
    if race is not None:
        lines += [f"  {line}" for line in race_headline(race)]
        lines.append(f"  {race_lead(race)}")
        lines += [f"    {row}" for row in race_table(race)]
    elif team.race_skipped is not None:
        lines.append(f"  {team.race_skipped}")
    outlook = team.outlook
    if outlook is None:
        lines.append(f"  {team.skipped}")
        return "\n".join(lines)
    lines += [f"  {line}" for line in headline(outlook)]
    rows = table(outlook)
    if rows:
        lines.append(f"  {TABLE_LEAD}")
        lines += [f"    {row}" for row in rows]
    matches = bracket(outlook)
    if matches:
        lines.append(f"  {BRACKET_LEAD}")
        lines += [f"    {line}" for line in matches]
    lines += [f"  {line}" for line in cautions(outlook)]
    return "\n".join(lines)


def notes(report: PlayoffsReport, places: Places) -> list[str]:
    """The report's notes: how the chance at the title is worked out unless every league
    gives the chance to be the last team left in its place, and how that one is where any
    league gives it."""
    source = [report.source_note] if report.source_note else []
    last = [team.last_team for team in report.teams if team.last_team is not None]
    shown = _notes(
        places,
        title=not last or len(last) < len(report.teams),
        last_team=any(outlook.survival is not None for outlook in last),
    )
    return [*shown, *source, *report.season_notes, ATTRIBUTION]


def heading(report: PlayoffsReport) -> str:
    return f"Chances in the playoffs, from week {report.week} of {report.season}"


def render_text(report: PlayoffsReport) -> str:
    sections = [heading(report), *(_text_team(team) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report, COMMANDS))
