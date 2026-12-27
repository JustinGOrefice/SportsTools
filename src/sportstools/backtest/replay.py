"""Replays past weeks: what the tool would have projected, and what then happened.

Each week is projected from only what was known before it. The data is first cut down to
the season and the one before, which is all the weekly commands load, so a replayed week
gets the projection and the spread those commands would have shown at the time.

Two things are known here that were not known then. Only players who went on to play are
kept, because a projection assumes the player plays, and each is placed on the team he
played for. The betting lines are the ones nflverse holds now, which are closing lines.
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Self

from sportstools.backtest.models import GradedPlayer, WeekReplay
from sportstools.projections.base import ProjectionSource
from sportstools.projections.models import PLAYER_POSITIONS, Dataset, Game, GameLog, Schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.scoring import score
from sportstools.sleeper.models import ScoringSettings

# Builds the projection source to test from the data it may see. The baseline when None.
SourceFactory = Callable[[Dataset], ProjectionSource]


def season_window(dataset: Dataset, season: int) -> Dataset:
    """The dataset with only `season` and the one before it."""
    keep = (season - 1, season)
    logs = {}
    for player_id, player_logs in dataset.logs.items():
        kept = [log for log in player_logs if log.season in keep]
        if kept:
            logs[player_id] = kept
    positions = {player_id: dataset.positions[player_id] for player_id in logs}
    games = [game for game in dataset.schedule.games if game.season in keep]
    absences = {when: out for when, out in dataset.absences.items() if when[0] in keep}
    return Dataset(
        logs,
        positions,
        Schedule(games),
        dataset.unmatched,
        fetched_at=dataset.fetched_at,
        absences=absences,
        published=dataset.published,
    )


def finished_weeks(schedule: Schedule, season: int, first_week: int = 1) -> list[int]:
    """The weeks of a season, from `first_week`, in which every game has been played."""
    played: dict[int, list[bool]] = defaultdict(list)
    for game in schedule.games:
        if game.season == season and game.week >= first_week:
            played[game.week].append(game.played)
    return sorted(week for week, games in played.items() if all(games))


def graded_weeks(dataset: Dataset, season: int, first_week: int = 1) -> list[int]:
    """The finished weeks of a season that can be graded.

    None while nflverse has no statistics of it, when the reviews would count every player
    with earlier statistics as not having played and the backtest would grade no player. A
    week with a game whose statistics are still waited for (`Dataset.awaits`) is not graded
    yet either, since its players would count as not having played.
    """
    if not dataset.has_statistics(season):
        return []
    waiting = {game.week for game in dataset.unpublished(season) if dataset.awaits(game)}
    finished = finished_weeks(dataset.schedule, season, first_week)
    return [week for week in finished if week not in waiting]


@dataclass(frozen=True)
class Gaps:
    """The games of a season's finished weeks that have no statistics here."""

    # Those still waited for: their weeks are not graded yet.
    waiting: Sequence[Game] = ()
    # Those no longer waited for: their weeks are graded without them.
    left_out: Sequence[Game] = ()

    def within(self, weeks: Callable[[int], bool]) -> Self:
        """The gaps in the weeks that `weeks` picks."""
        return type(self)(
            tuple(game for game in self.waiting if weeks(game.week)),
            tuple(game for game in self.left_out if weeks(game.week)),
        )


def gaps_in(dataset: Dataset, season: int) -> Gaps:
    """The games of a season's finished weeks that have no statistics here. A week with a
    game still to play is not finished, so none of its games is one."""
    finished = set(finished_weeks(dataset.schedule, season))
    missing = [game for game in dataset.unpublished(season) if game.week in finished]
    return Gaps(
        tuple(game for game in missing if dataset.awaits(game)),
        tuple(game for game in missing if not dataset.awaits(game)),
    )


def _results(dataset: Dataset, season: int) -> dict[int, dict[str, GameLog]]:
    """What each player did in each week of a season, by week and player id."""
    results: dict[int, dict[str, GameLog]] = defaultdict(dict)
    for player_id, logs in dataset.logs.items():
        for log in logs:
            if log.season == season:
                results[log.week][player_id] = log
    return results


def replay_season(  # noqa: PLR0913 - every option after `scoring` is named
    dataset: Dataset,
    season: int,
    scoring: ScoringSettings,
    *,
    first_week: int = 1,
    source: SourceFactory | None = None,
    positions: Collection[str] = PLAYER_POSITIONS,
) -> list[WeekReplay]:
    """Each finished week of a season as the tool would have projected it under `scoring`,
    for the players at `positions`: unless others are named, every player's but no team
    defence's."""
    window = season_window(dataset, season)
    projector = Projector(window, source=source(window) if source else None)
    results = _results(window, season)
    weeks = []
    for week in graded_weeks(window, season, first_week):
        played = results.get(week, {})
        teams: dict[str, str | None] = {player_id: log.team for player_id, log in played.items()}
        projections = projector.source.project_week(season, week, teams)
        spreads = projector.spread_model(scoring, season, week)
        players = []
        for player_id, log in sorted(played.items()):
            projection = projections.get(player_id)
            if projection is None or projection.position not in positions:
                continue  # nothing to go on, such as a player's first game in two seasons
            scored = score(projection, scoring, spreads)
            players.append(
                GradedPlayer(
                    season=season,
                    week=week,
                    player_id=player_id,
                    position=projection.position,
                    team=log.team,
                    opponent=log.opponent,
                    projected=scored.mean,
                    spread=scored.sd,
                    actual=scoring.points(log.stats),
                    games=projection.games,
                )
            )
        weeks.append(WeekReplay(season, week, tuple(players)))
    return weeks


def replay(  # noqa: PLR0913 - every option after `scoring` is named
    dataset: Dataset,
    seasons: Iterable[int],
    scoring: ScoringSettings,
    *,
    first_week: int = 1,
    source: SourceFactory | None = None,
    positions: Collection[str] = PLAYER_POSITIONS,
) -> list[WeekReplay]:
    """The finished weeks of each season, oldest first, for the players at `positions`."""
    return [
        week
        for season in sorted(set(seasons))
        for week in replay_season(
            dataset, season, scoring, first_week=first_week, source=source, positions=positions
        )
    ]
