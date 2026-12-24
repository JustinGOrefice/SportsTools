"""Each player's outlook for a week under one league's scoring rules."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sportstools.projections.base import (
    LineBasis,
    PointsProjection,
    ProjectionSource,
    StatProjection,
)
from sportstools.projections.baseline import Baseline, BaselineConfig
from sportstools.projections.line_source import WEEK as LINES_WEEK
from sportstools.projections.line_source import LineSummary, line_summary
from sportstools.projections.lines import (
    ANYTIME_TD,
    KICKING_POINTS,
    PASSING_TDS,
    PASSING_YARDS,
    RECEIVING_YARDS,
    RECEPTIONS,
    RUSHING_YARDS,
)
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import EASTERN
from sportstools.projections.scoring import score
from sportstools.projections.spread import SpreadModel, backtest, backtest_weeks
from sportstools.promos.report import when
from sportstools.sleeper.models import League, Player, ScoringSettings

# Sleeper's injury statuses for a player who will not play, compared without case.
# "Doubtful" is included because players listed as doubtful very rarely play.
RULED_OUT = frozenset({"out", "doubtful", "ir", "pup", "sus", "cov", "na", "dnr"})

# The statuses among them that cover only the next game, and say nothing about the weeks
# after it.
SHORT_TERM = frozenset({"out", "doubtful"})

# The fewest points from absent teammates' chances that a reason mentions.
COVERING_SHOWN = 1.0

# Sleeper's status for a player who may or may not play, compared without case.
QUESTIONABLE = "questionable"

# What share of his projection a player listed questionable scored when he played. In
# nflverse's injury reports for 2013 to 2026, players projected for 5 points or more who
# were listed questionable before kickoff scored 0.89 of their projection when they played,
# both in 2013-2019 and in 2020-2026, against 0.99 for players with no status. About one in
# three of them did not play at all.
QUESTIONABLE_SCORE = 0.89
_QUESTIONABLE_CUT = round((1 - QUESTIONABLE_SCORE) * 100)

# The smallest cut a reason mentions: anything less rounds to nothing.
QUESTIONABLE_SHOWN = 0.05

# The note beside projections that may include that cut.
QUESTIONABLE_NOTE = (
    "A player listed questionable for the next game has his projection cut by "
    f"{_QUESTIONABLE_CUT}%, which is how far below their projections "
    "such players have scored when they played."
)


def no_statistics_note(season: int, *, lines: bool = False) -> str:
    """What each report that rests on the projections says while nflverse has no statistics of
    its season: before the season's first game, and until they are out after it. `lines`
    says that week 1's betting lines fill some of the players without any."""
    rookie = (
        "has none unless the betting lines on his week-1 game give him one"
        if lines
        else "has no projection"
    )
    return (
        f"nflverse has no statistics of the {season} season yet, so the projections rest on "
        f"last season's games, and a player without any, such as a rookie, {rookie}."
    )


# What a projection from betting lines is called beside its figures.
LINES_LABEL = "From betting lines, not checked on past seasons"

# What each market a projection from betting lines reads gives him, in a reason's words.
MARKET_WORDS = {
    PASSING_YARDS: "passing yards",
    PASSING_TDS: "passing touchdowns",
    RUSHING_YARDS: "rushing yards",
    RECEPTIONS: "catches",
    RECEIVING_YARDS: "receiving yards",
    ANYTIME_TD: "touchdowns",
    KICKING_POINTS: "kicking points",
}

# The families of statistics, in `lines.FAMILIES`'s order, and those that matter enough at
# each position for a reason to say when no book priced one: a receiver's passing and
# rushing are filled too, but come to almost nothing.
FAMILY_NAMES = ("passing", "rushing", "receiving")
MAIN_FAMILIES = {
    "QB": frozenset({"passing", "rushing"}),
    "RB": frozenset({"rushing", "receiving"}),
    "FB": frozenset({"rushing", "receiving"}),
    "WR": frozenset({"receiving"}),
    "TE": frozenset({"receiving"}),
}


def joined(items: Sequence[str]) -> str:
    """Items as a sentence lists them: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def read_times(read_at: Sequence[datetime]) -> str:
    """When the lines were read, in Eastern time, as the schedule's kickoffs are: one time, or
    "between" the first and the last."""
    if not read_at:
        return "at a time not kept"
    first, last = when(min(read_at), EASTERN), when(max(read_at), EASTERN)
    return first if first == last else f"between {first} and {last}"


def lines_note(summary: LineSummary) -> str:
    """What the reports say in week 1 of how its betting lines project the players the
    projections have no game of. It stays once the season's statistics are out, while the
    later games of the week are still to play."""
    return (
        "In week 1, a player the projections have no game of from this season or last, such "
        "as a rookie, is projected from the betting lines on his game where books price him, "
        f"read {read_times(summary.read_at)} for {summary.games_read} of week 1's "
        f"{summary.games} games. A yards or kicking line is read as his middle outcome, moved "
        "by its price, but a receiver's or tight end's rushing line as his middle whatever "
        "its price, since how such games spread was not measured. A catches or "
        "passing-touchdowns line is read as a count from the chance of going over. His "
        "touchdowns come from the anytime-touchdown price, and his other "
        "statistics, such as interceptions, fumbles lost and two-point plays, from his "
        "position's averages for the volume his lines give him. Neither these projections nor "
        "their ± ranges, the usual ones for a position and projection size, have been checked "
        "on past seasons, because past player lines are sold only on paid plans. In week 1 "
        "they count in start/sit calls, matchups, the chances to make the playoffs and to win "
        "the title, exposure and waiver pickups. Values and trades leave them out, and none is "
        "ever the drop for a waiver pickup, since a line covers one game."
    )


@dataclass(frozen=True)
class PlayerOutlook:
    player_id: str
    name: str
    position: str | None = None
    team: str | None = None
    injury_status: str | None = None
    # The expected fantasy points if the player plays. None when there is no projection.
    points: float | None = None
    # One standard deviation around `points`: the typical miss for projections like it.
    spread: float | None = None
    opponent: str | None = None
    home: bool | None = None
    kickoff: datetime | None = None
    # How many past games the projection rests on.
    games: int = 0
    bye: bool = False
    # Teammates not expected to play whose chances his projection counts, by name, and the
    # points those chances add to it.
    covering: tuple[str, ...] = ()
    covering_points: float = 0.0
    # The points taken off his projection because he is listed questionable.
    questionable_cut: float = 0.0
    # Whether he has no NFL team and counts at his rate all the same: see `averages`.
    unsigned: bool = False
    # The season he played no game in, when he has no NFL team and so gets no rate either.
    missed: int | None = None
    # What his projection rests on when it comes from the betting lines on his week-1 game,
    # because the projections have no game of his. None for every other projection.
    lines: LineBasis | None = None

    @property
    def projection(self) -> PointsProjection | None:
        """The expected points and spread together. None when there is no projection."""
        if self.points is None or self.spread is None:
            return None
        return PointsProjection(self.player_id, self.points, self.spread)

    @property
    def teamless(self) -> bool:
        """Whether he has no NFL team. A player Sleeper's list does not have is not said to
        have none: he has no position either, and nothing is known of him."""
        return self.team is None and self.position is not None

    def covering_reason(self) -> str | None:
        """What absent teammates' chances add to his projection, when it is enough to say."""
        if not self.covering or self.covering_points < COVERING_SHOWN:
            return None
        names = self.covering
        listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        return (
            f"{self.covering_points:.1f} of {self.name}'s projected points come from chances "
            f"left by {listed}, not expected to play."
        )

    def questionable_reason(self) -> str | None:
        """What being listed questionable does to his projection, when it does anything."""
        if self.questionable_cut < QUESTIONABLE_SHOWN:
            return None
        return (
            f"About 1 in 3 players listed questionable sit, and those who play score about "
            f"{_QUESTIONABLE_CUT}% below their projection, so {self.name}'s is cut by "
            f"{self.questionable_cut:.1f} points."
        )

    def basis_label(self) -> str | None:
        """What his figures are, beside them, when they are not the projections' own: from
        betting lines. None otherwise."""
        return LINES_LABEL if self.lines is not None else None

    def lines_reason(self) -> str | None:
        """Where a projection from betting lines comes from, and that neither it nor its ±
        range has been checked. None for any other projection."""
        basis = self.lines
        if basis is None:
            return None
        by_count: dict[int, list[str]] = {}
        for market, books in basis.books:
            by_count.setdefault(len(books), []).append(MARKET_WORDS.get(market, market))
        priced = ", ".join(
            f"his {joined(words)} from {count} book{'' if count == 1 else 's'}"
            for count, words in by_count.items()
        )
        reasons = [
            f"Projected from betting lines read {read_times(basis.read_at)}, because the "
            f"projections have no game of his from this season or last: {priced}."
        ]
        main = MAIN_FAMILIES.get(self.position or "", frozenset())
        lined = [family for family in FAMILY_NAMES if family not in basis.filled]
        for family in FAMILY_NAMES:
            if family in basis.filled and family in main and lined:
                reasons.append(
                    f"Books priced no {family} for him, so his {family} is his position's "
                    f"usual share of his {joined(lined)}."
                )
        if basis.touchdowns == "yards":
            reasons.append(
                "No touchdown price could be used, so his touchdowns are his position's "
                "usual rate for his yards."
            )
        if basis.questionable and (self.injury_status or "").casefold() == QUESTIONABLE:
            reasons.append(
                "He was listed questionable when they were read, so they knew it, and his "
                "projection is not cut for it."
            )
        reasons.append(
            "Neither this way of projecting nor its ± range has been checked on past seasons."
        )
        return " ".join(reasons)

    def same_game(self, other: PlayerOutlook) -> bool:
        """Whether the two play in the same game this week, as teammates or as opponents."""
        if self.team is None or self.opponent is None:
            return False
        return self.team in (other.team, other.opponent)


class Projector:
    """Projects players and scores the projections under a league's rules.

    `dataset` supplies the schedule and the past results the spread is measured against.
    The projections come from `source`, which is the nflverse baseline unless another
    source is given; `config` only applies to the baseline. Each spread is widened by the
    source's own spread setting.
    """

    def __init__(
        self,
        dataset: Dataset,
        config: BaselineConfig | None = None,
        source: ProjectionSource | None = None,
    ) -> None:
        self.dataset = dataset
        self.source: ProjectionSource = source or Baseline(dataset, config)
        self._spreads: dict[tuple[object, ...], SpreadModel] = {}
        self._averages: dict[tuple[int, int], Mapping[str, StatProjection]] = {}

    def season_notes(self, season: int, week: int) -> tuple[str, ...]:
        """What to say of every projection for a week of a season: that nflverse has no
        statistics of the season yet, until it has, and in week 1 how its betting lines
        project the players the projections have no game of, when they do."""
        summary = line_summary(self.source, season) if week == LINES_WEEK else None
        notes = []
        if not self.dataset.has_statistics(season):
            notes.append(no_statistics_note(season, lines=summary is not None))
        if summary is not None:
            notes.append(lines_note(summary))
        return tuple(notes)

    def spread_model(self, scoring: ScoringSettings, season: int, week: int) -> SpreadModel:
        """How far past projections missed under this scoring, measured before this week."""
        key = (season, week, *sorted(scoring.weights.items()))
        if key not in self._spreads:
            weeks = backtest_weeks(self.dataset.schedule, season, week)
            samples = backtest(self.source, self.dataset, scoring, weeks)
            self._spreads[key] = SpreadModel(samples, self.source.spread_scale)
        return self._spreads[key]

    def outlooks(  # noqa: PLR0913 - the flag for the betting lines is named
        self,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
        *,
        lines: bool = True,
    ) -> list[PlayerOutlook]:
        """The outlook for each of the given players, in the order given.

        A player whose injury status rules him out is not expected to play, and the source
        may hand his chances to his teammates. Out and doubtful only cover the next week to
        be played, so a later week counts only the longer absences, such as injured reserve.
        Today's statuses say nothing about a week already played, so the source goes by its
        own data there.

        A player listed questionable for the next week to be played has his projection cut
        to `QUESTIONABLE_SCORE` of it, which is what such players scored when they played.
        The chance that he sits is left to the reasons, because a manager who checks before
        kickoff can still start someone else. A projection from betting lines is not cut when
        he was listed questionable at every read of the lines it uses, since they knew it.

        With `lines` False a player projected from the betting lines on his week-1 game has
        no projection, as for the values and trades, which a line on one game cannot judge.
        """
        teams = {player_id: player.team for player_id, player in players.items()}
        next_week = self._next_week(season, week)
        absent = self.absent(players, season, week) if week >= next_week else None
        projections = self.source.project_week(season, week, teams, absent=absent)
        spreads = self.spread_model(league.scoring, season, week)
        outlooks = []
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                outlooks.append(PlayerOutlook(player_id, f"Unknown player {player_id}"))
                continue
            game = self.dataset.schedule.game_for(season, week, player.team)
            stat_projection = projections.get(player_id)
            if stat_projection is not None and stat_projection.lines is not None and not lines:
                stat_projection = None
            basis = stat_projection.lines if stat_projection else None
            scored = score(stat_projection, league.scoring, spreads) if stat_projection else None
            covering_points = (
                league.scoring.points(stat_projection.covering_stats) if stat_projection else 0.0
            )
            share = (
                QUESTIONABLE_SCORE
                if week == next_week
                and (player.injury_status or "").casefold() == QUESTIONABLE
                and scored is not None
                and scored.mean > 0
                and not (basis is not None and basis.questionable)
                else 1.0
            )
            outlooks.append(
                PlayerOutlook(
                    player_id=player_id,
                    name=player.name,
                    position=player.position,
                    team=player.team,
                    injury_status=player.injury_status,
                    points=scored.mean * share if scored else None,
                    spread=scored.sd if scored else None,
                    opponent=game.opponent_of(player.team) if game and player.team else None,
                    home=game.home == player.team if game else None,
                    kickoff=game.kickoff if game else None,
                    games=stat_projection.games if stat_projection else 0,
                    bye=player.team is not None and game is None,
                    covering=tuple(
                        players[teammate].name if teammate in players else teammate
                        for teammate in stat_projection.covering
                    )
                    if stat_projection
                    else (),
                    covering_points=covering_points * share,
                    questionable_cut=scored.mean * (1 - share) if scored else 0.0,
                    lines=basis,
                )
            )
        return outlooks

    def averages(
        self,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
    ) -> dict[str, PlayerOutlook]:
        """Each of the given players at the points he scores in an average game, from his games
        before `week`: his rate between seasons, when no week of one is left to count.

        Nothing of one week is in it: no opponent, no betting line, no bye and no injury, his
        own or a teammate's.

        A player with no NFL team keeps his rate too, and is marked as unsigned, if he played
        in the season last played, because he may be signed again. One who played no game in
        it either has most likely stopped playing, which Sleeper's list does not say, so he
        gets no points. The season last played is the latest with statistics from before
        `week`: in the hours after a season's first game there are none of it yet.
        """
        if (season, week) not in self._averages:
            self._averages[(season, week)] = self.source.project_average(season, week)
        projections = self._averages[(season, week)]
        spreads = self.spread_model(league.scoring, season, week)
        latest = max(
            (
                log.season
                for logs in self.dataset.logs.values()
                for log in logs
                if (log.season, log.week) < (season, week)
            ),
            default=season,
        )
        found = {}
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                found[player_id] = PlayerOutlook(player_id, f"Unknown player {player_id}")
                continue
            missed = player.team is None and not self._played_in(player_id, latest)
            projection = None if missed else projections.get(player_id)
            scored = score(projection, league.scoring, spreads) if projection else None
            found[player_id] = PlayerOutlook(
                player_id=player_id,
                name=player.name,
                position=player.position,
                team=player.team,
                injury_status=player.injury_status,
                points=scored.mean if scored else None,
                spread=scored.sd if scored else None,
                games=projection.games if projection else 0,
                unsigned=player.team is None and projection is not None,
                missed=latest if missed else None,
            )
        return found

    def _played_in(self, player_id: str, season: int) -> bool:
        return any(log.season == season for log in self.dataset.logs.get(player_id, ()))

    def absent(self, players: Mapping[str, Player], season: int, week: int) -> frozenset[str]:
        """The players not expected to play in `week`, from their injury statuses."""
        statuses = RULED_OUT if week <= self._next_week(season, week) else RULED_OUT - SHORT_TERM
        return frozenset(
            player_id
            for player_id, player in players.items()
            if (player.injury_status or "").casefold() in statuses
        )

    def _next_week(self, season: int, week: int) -> int:
        """The first week of the season with a game still to be played, or `week` if the
        schedule has none."""
        return min(
            (
                game.week
                for game in self.dataset.schedule.games
                if game.season == season and not game.played
            ),
            default=week,
        )
