# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how often a starter expected to play this week misses a later game (#248).

`waivers` counts a player's worth as cover for an injury: in each week after this one,
every starter has a chance of missing his game, and a bench player who would fill in saves
points. That chance is `MISS_CHANCES` in `src/sportstools/waivers/cover.py`, by how many
weeks ahead the game is. This measures it on the seasons up to --held-out-from and checks
it on the seasons from then on, which the fit did not see. It prints only totals, never a
player.

    uv run python scripts/cover_chance.py
    uv run python scripts/cover_chance.py --first 2013 --last 2025 --held-out-from 2021

It reads nflverse's public weekly player statistics, snap counts, schedules and injury
reports (CC BY 4.0), which `sportstools` downloads too, into --cache-dir. None of it is
ever committed.

A starter, at a week of a season, is a quarterback, running back, receiver or tight end
ranked among the starters of a league of 12 teams starting 12 quarterbacks, 30 running
backs, 42 receivers and 12 tight ends, by half-PPR points a game in the games he played
up to that week, with three games at least. He counts at a week only if he played in it
and the injury report before that week's game did not list him as out or doubtful, which
is what `waivers` knows of a starter it expects to play this week. For each later week of
the regular season in which his team has a game, he missed it when nflverse's snap counts
have no offensive snap for him, whatever the reason: an injury, an illness, a suspension or
a benching. Week 18 is left out, since fantasy seasons end before it. nflverse's snap
counts start in 2013, so --first is 2013 unless given, and a season whose week 1 has no
snaps is skipped.

Kickers are measured the same way (#260), ranked by Sleeper's default kicking points,
with a game missed when he had no special-teams snap in it. It prints their games missed
beside the other positions' chances, and beside those chances times a factor fitted on
the first seasons.

So are individual defenders (#1): linemen, linebackers and defensive backs, at nflverse's
group for each, ranked among the starters of a league of 12 teams starting 24 of each and a
defenders' flex, shared between the linebackers and defensive backs, by the common scoring
for defenders (`DEFENDER_WEIGHTS` in `src/sportstools/projections/defenders.py`), with a
game missed when he had no defensive snap in it. They are printed as the kickers are.

It also checks, on the seasons held out, that two starters miss the same later week about
as often as the chance squared, as `waivers` counts two absences (#259): it counts the
pairs of starters expected to play at a week whose teams play a later week, and the pairs
who both missed it.
"""

import argparse
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sportstools.projections.models import DEFENDER_POSITIONS
from sportstools.projections.nflverse import (
    ABSENT_STATUSES,
    PLAYER_COLUMNS,
    POSITION_NAMES,
    SCHEDULE_COLUMNS,
    SNAP_COLUMNS,
    SNAP_FIRST_SEASON,
    STAT_FRAME_COLUMNS,
    TEAM_NAMES,
    defender_line,
    defensive_games,
    snap_shares,
    stat_line,
)
from sportstools.values.ages import HALF_PPR
from sportstools.waivers.cover import KICKER_MISS_CHANCES, MISS_CHANCES

# How many starters a league of 12 teams has at each position, as in backtest_stash.py, and
# at each defender's for a league that starts two of each and a defenders' flex.
STARTERS: Mapping[str, int] = {
    "QB": 12,
    "RB": 30,
    "WR": 42,
    "TE": 12,
    "K": 12,
    "DL": 24,
    "LB": 30,
    "DB": 30,
}

# The positions whose chances `MISS_CHANCES` holds, measured together.
SKILL = ("QB", "RB", "WR", "TE")

# Sleeper's default points for a kicker's field goal by its distance, in nflverse's
# buckets, and for an extra point. A miss of either costs a point. Only used to rank them.
FIELD_GOALS: Mapping[str, float] = {
    "fg_made_0_19": 3.0,
    "fg_made_20_29": 3.0,
    "fg_made_30_39": 3.0,
    "fg_made_40_49": 4.0,
    "fg_made_50_59": 5.0,
    "fg_made_60_": 5.0,
}
KICKING_COLUMNS = (*FIELD_GOALS, "fg_missed", "pat_made", "pat_missed")

# The fewest games a player needs before he is ranked.
FEWEST_GAMES = 3

# The last week counted: fantasy seasons end before week 18.
LAST_WEEK = 17


@dataclass(frozen=True)
class Seasons:
    """What the measure reads for each season, from nflverse."""

    # Half-PPR points by player, season and week, for the weeks he has a line.
    points: Mapping[tuple[str, int], Mapping[int, float]]
    positions: Mapping[str, str]
    # The players with an offensive snap in each game, by season and week.
    played: Mapping[tuple[int, int], frozenset[str]]
    # Each player's team in each week he has a line.
    teams: Mapping[tuple[str, int, int], str]
    # The weeks each team has a game, by season.
    games: Mapping[tuple[str, int], frozenset[int]]
    # The players listed out or doubtful before each week's game.
    listed_out: Mapping[tuple[int, int], frozenset[str]]


def team_name(name: object) -> str:
    """A team's name as both nflverse's statistics and its schedules give it.

    Its schedules name the Rams STL to 2015, the Chargers SD to 2016 and the Raiders OAK to
    2019, where its statistics name them as they are now in every season. Both are put in
    today's names, or in those seasons those teams' starters would have no later games.
    """
    text = str(name)
    return TEAM_NAMES.get(text, text)


def _games(rows: Iterable[Mapping[str, object]]) -> dict[tuple[str, int], frozenset[int]]:
    """The weeks each team has a regular-season game, by team and season."""
    games: defaultdict[tuple[str, int], set[int]] = defaultdict(set)
    for row in rows:
        if row.get("game_type") == "REG":
            for side in ("home_team", "away_team"):
                games[(team_name(row[side]), int(float(str(row["season"]))))].add(
                    int(float(str(row["week"])))
                )
    return {key: frozenset(weeks) for key, weeks in games.items()}


def _listed_out(rows: Iterable[Mapping[str, object]]) -> dict[tuple[int, int], frozenset[str]]:
    """The players listed out or doubtful before each regular-season week's game."""
    found: defaultdict[tuple[int, int], set[str]] = defaultdict(set)
    for row in rows:
        if row.get("game_type") == "REG" and row.get("report_status") in ABSENT_STATUSES:
            found[(int(float(str(row["season"]))), int(float(str(row["week"]))))].add(
                str(row.get("gsis_id"))
            )
    return {when: frozenset(ids) for when, ids in found.items()}


def kicker_points(row: Mapping[str, object]) -> float:
    """A kicker's points in a game, by Sleeper's default scoring."""

    def number(column: str) -> float:
        value = row.get(column)
        return float(value) if isinstance(value, int | float) else 0.0

    made = sum(points * number(column) for column, points in FIELD_GOALS.items())
    return made + number("pat_made") - number("fg_missed") - number("pat_missed")


def kicked(
    snap_rows: Iterable[Mapping[str, object]], player_rows: Iterable[Mapping[str, object]]
) -> dict[tuple[int, int], set[str]]:
    """The players with a special-teams snap in each regular-season game, by season and
    week: how a kicker is known to have played."""
    ids = {
        str(row["pfr_id"]).strip(): str(row["gsis_id"]).strip()
        for row in player_rows
        if isinstance(row.get("pfr_id"), str) and isinstance(row.get("gsis_id"), str)
    }
    found: defaultdict[tuple[int, int], set[str]] = defaultdict(set)
    for row in snap_rows:
        gsis_id = ids.get(str(row.get("pfr_player_id")))
        snaps = row.get("st_snaps")
        regular = row.get("game_type") == "REG"
        if gsis_id and regular and isinstance(snaps, int | float) and snaps > 0:
            found[(int(float(str(row["season"]))), int(float(str(row["week"]))))].add(gsis_id)
    return found


def load(first: int, last: int, cache_dir: Path) -> Seasons:
    """The seasons from `first` to `last`, from nflverse."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    seasons = list(range(first, last + 1))
    stats = nflreadpy.load_player_stats(seasons).select(
        list(dict.fromkeys((*STAT_FRAME_COLUMNS, *KICKING_COLUMNS)))
    )
    points: defaultdict[tuple[str, int], dict[int, float]] = defaultdict(dict)
    positions: dict[str, str] = {}
    teams: dict[tuple[str, int, int], str] = {}
    for row in stats.iter_rows(named=True):
        raw = str(row.get("position"))
        position = POSITION_NAMES.get(raw, raw)
        group = str(row.get("position_group"))
        defender = position not in STARTERS and group in DEFENDER_POSITIONS
        if row.get("season_type") != "REG" or not (position in STARTERS or defender):
            continue
        player, season, week = str(row["player_id"]), int(row["season"]), int(row["week"])
        position = group if defender else position
        positions[player] = position
        if position == "K":
            points[(player, season)][week] = kicker_points(row)
        else:
            line = defender_line(row, position) if defender else stat_line(row, position)
            points[(player, season)][week] = HALF_PPR.points(line)
        teams[(player, season, week)] = team_name(row.get("team"))
    snaps = nflreadpy.load_snap_counts(seasons).select((*SNAP_COLUMNS, "st_snaps"))
    snap_rows = list(snaps.iter_rows(named=True))
    players = list(nflreadpy.load_players().select(PLAYER_COLUMNS).iter_rows(named=True))
    shares = snap_shares(snap_rows, players)
    played: defaultdict[tuple[int, int], set[str]] = defaultdict(set)
    for (player, season, week), share in shares.items():
        if share > 0 and positions.get(player) not in {"K", *DEFENDER_POSITIONS}:
            played[(season, week)].add(player)
    for when, ids in kicked(snap_rows, players).items():
        played[when] |= {player for player in ids if positions.get(player) == "K"}
    for player, season, week in defensive_games(snap_rows, players):
        if positions.get(player) in DEFENDER_POSITIONS:
            played[(season, week)].add(player)
    schedule = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
    return Seasons(
        points,
        positions,
        {when: frozenset(ids) for when, ids in played.items()},
        teams,
        _games(schedule.iter_rows(named=True)),
        _listed_out(nflreadpy.load_injuries(seasons).iter_rows(named=True)),
    )


def starters(seasons: Seasons, season: int, week: int) -> list[tuple[str, str]]:
    """The starters at a week, with their positions: ranked by points a game up to it."""
    ranked: defaultdict[str, list[tuple[float, str]]] = defaultdict(list)
    for (player, of), weekly in seasons.points.items():
        if of != season:
            continue
        games = [points for when, points in weekly.items() if when <= week]
        if len(games) >= FEWEST_GAMES:
            ranked[seasons.positions[player]].append((sum(games) / len(games), player))
    found = []
    for position, group in ranked.items():
        group.sort(reverse=True)
        found += [(player, position) for _, player in group[: STARTERS[position]]]
    return found


@dataclass
class Tally:
    """Later games looked at and missed, by weeks ahead."""

    games: defaultdict[int, int]
    missed: defaultdict[int, int]

    @classmethod
    def empty(cls) -> Tally:
        return cls(defaultdict(int), defaultdict(int))


def tally(seasons: Seasons, years: Iterable[int], by_position: Mapping[str, Tally]) -> None:
    """Count, for each starter expected to play at a week, the later games he missed."""
    for season in years:
        if (season, 1) not in seasons.played:
            continue
        for week in range(FEWEST_GAMES, LAST_WEEK):
            played = seasons.played.get((season, week), frozenset())
            out = seasons.listed_out.get((season, week), frozenset())
            for player, position in starters(seasons, season, week):
                team = seasons.teams.get((player, season, week))
                if player not in played or player in out or team is None:
                    continue
                for later in range(week + 1, LAST_WEEK + 1):
                    if later not in seasons.games.get((team, season), frozenset()):
                        continue
                    ahead = later - week
                    by_position[position].games[ahead] += 1
                    if player not in seasons.played.get((season, later), frozenset()):
                        by_position[position].missed[ahead] += 1


@dataclass
class Pairs:
    """Pairs of starters looked at in the same later week, and those of which both missed
    it, by weeks ahead."""

    pairs: defaultdict[int, int]
    both: defaultdict[int, int]

    @classmethod
    def empty(cls) -> Pairs:
        return cls(defaultdict(int), defaultdict(int))


def together(seasons: Seasons, years: Iterable[int], found: Pairs) -> None:
    """Count, for the starters expected to play at a week, the pairs of them whose teams
    play a later week, and the pairs who both missed it (#259)."""
    for season in years:
        if (season, 1) not in seasons.played:
            continue
        for week in range(FEWEST_GAMES, LAST_WEEK):
            played = seasons.played.get((season, week), frozenset())
            out = seasons.listed_out.get((season, week), frozenset())
            expected = [
                (player, team)
                for player, position in starters(seasons, season, week)
                if position in SKILL
                and player in played
                and player not in out
                and (team := seasons.teams.get((player, season, week))) is not None
            ]
            for later in range(week + 1, LAST_WEEK + 1):
                playing = [
                    player
                    for player, team in expected
                    if later in seasons.games.get((team, season), frozenset())
                ]
                then = seasons.played.get((season, later), frozenset())
                missed = sum(player not in then for player in playing)
                found.pairs[later - week] += len(playing) * (len(playing) - 1) // 2
                found.both[later - week] += missed * (missed - 1) // 2


def check_together(found: Pairs, fitted: Mapping[int, float]) -> None:
    """The pairs of starters who both missed a later week beside the chance squared, which
    `waivers` counts for two absences, as if each starter missed on his own."""
    print("ahead    pairs   both  expected")
    total = (0, 0.0)
    for ahead in sorted(found.pairs):
        expected = chance(fitted, ahead) ** 2 * found.pairs[ahead]
        print(f"{ahead:>5} {found.pairs[ahead]:>8} {found.both[ahead]:>6} {expected:>9.0f}")
        total = (total[0] + found.both[ahead], total[1] + expected)
    print(f"all: both missed {total[0]}, expected {total[1]:.0f}")
    print()


def shares(tallies: Mapping[str, Tally]) -> dict[int, float]:
    """The share of later games missed, by weeks ahead, over every position together."""
    games: defaultdict[int, int] = defaultdict(int)
    missed: defaultdict[int, int] = defaultdict(int)
    for found in tallies.values():
        for ahead, count in found.games.items():
            games[ahead] += count
            missed[ahead] += found.missed[ahead]
    return {ahead: missed[ahead] / games[ahead] for ahead in sorted(games)}


def chance(fitted: Mapping[int, float], ahead: int) -> float:
    """A fitted chance, the furthest one kept for weeks further ahead than it goes."""
    return fitted[min(ahead, max(fitted))]


def print_table(title: str, tallies: Mapping[str, Tally]) -> None:
    """The share missed and the games looked at by weeks ahead, for each position and all
    together."""
    print(title)
    every = shares(tallies)
    print("ahead " + "".join(f"{name:>14}" for name in (*STARTERS, "all")))
    for ahead, share in every.items():
        cells = []
        for found in tallies.values():
            games = found.games[ahead]
            cells.append(f"{found.missed[ahead] / games if games else 0.0:7.3f} {games:>6}")
        total = sum(found.games[ahead] for found in tallies.values())
        cells.append(f"{share:7.3f} {total:>6}")
        print(f"{ahead:>5} " + "".join(cells))
    print()


def check(tallies: Mapping[str, Tally], fitted: Mapping[int, float]) -> None:
    """The games missed beside the games the fitted chances expect."""
    every = (0, 0.0)
    for position, found in tallies.items():
        missed = sum(found.missed.values())
        expected = sum(chance(fitted, ahead) * games for ahead, games in found.games.items())
        print(f"{position}: missed {missed}, expected {expected:.0f}")
        every = (every[0] + missed, every[1] + expected)
    print(f"all: missed {every[0]}, expected {every[1]:.0f}")
    print()


def kickers(
    fitted: Tally, held_out: Tally, chances: Mapping[int, float], name: str = "Kickers"
) -> None:
    """Kickers' games missed beside the other positions' chances, and beside those chances
    times a factor fitted on the first seasons (#260). Defenders' are printed the same way,
    under their own `name`."""

    def expected(found: Tally) -> float:
        return sum(chance(chances, ahead) * games for ahead, games in found.games.items())

    factor = sum(fitted.missed.values()) / expected(fitted)
    missed = sum(held_out.missed.values())
    print(f"{name} fitted: missed {sum(fitted.missed.values())} of {sum(fitted.games.values())}")
    print(
        f"{name} fitted: expected {expected(fitted):.0f} at the other chances, factor {factor:.3f}"
    )
    print(
        f"{name} held out: missed {missed} of {sum(held_out.games.values())}, expected "
        f"{expected(held_out):.0f} at the other chances, {factor * expected(held_out):.0f} "
        "with the factor"
    )
    print()


def merged(tallies: Iterable[Tally]) -> Tally:
    """Several tallies as one."""
    found = Tally.empty()
    for one in tallies:
        for ahead, games in one.games.items():
            found.games[ahead] += games
            found.missed[ahead] += one.missed[ahead]
    return found


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=SNAP_FIRST_SEASON)
    parser.add_argument("--last", type=int, default=2025)
    parser.add_argument("--held-out-from", type=int, default=2021)
    parser.add_argument(
        "--cache-dir", type=Path, default=Path.home() / ".cache" / "sportstools" / "nflverse"
    )
    args = parser.parse_args(argv)
    seasons = load(args.first, args.last, args.cache_dir)
    fitted = {position: Tally.empty() for position in STARTERS}
    held_out = {position: Tally.empty() for position in STARTERS}
    tally(seasons, range(args.first, args.held_out_from), fitted)
    tally(seasons, range(args.held_out_from, args.last + 1), held_out)
    skill = {position: fitted[position] for position in SKILL}
    print_table(f"Fitted on {args.first} to {args.held_out_from - 1}", fitted)
    print_table(f"Held out, {args.held_out_from} to {args.last}", held_out)
    print("Held out, games missed beside the chances fitted on the seasons before:")
    check(held_out, shares(skill))
    kickers(fitted["K"], held_out["K"], shares(skill))
    for position in DEFENDER_POSITIONS:
        kickers(fitted[position], held_out[position], shares(skill), position)
    kickers(
        merged(fitted[position] for position in DEFENDER_POSITIONS),
        merged(held_out[position] for position in DEFENDER_POSITIONS),
        shares(skill),
        "Defenders",
    )
    every = {position: Tally.empty() for position in STARTERS}
    for position in STARTERS:
        for found in (fitted[position], held_out[position]):
            for ahead, games in found.games.items():
                every[position].games[ahead] += games
                every[position].missed[ahead] += found.missed[ahead]
    kept = shares({position: every[position] for position in SKILL})
    pairs = Pairs.empty()
    together(seasons, range(args.held_out_from, args.last + 1), pairs)
    print("Held out, two starters missing the same later week beside the chances squared:")
    check_together(pairs, shares(skill))
    print(f"Fitted on {args.first} to {args.last}, the chances to keep:")
    print(", ".join(f"{value:.3f}" for value in kept.values()))
    print(f"Kept now: {', '.join(f'{value:.3f}' for value in MISS_CHANCES)}")
    kicked = shares({"K": every["K"]})
    print(f"Kickers, {args.first} to {args.last}, the chances to keep:")
    print(", ".join(f"{value:.3f}" for value in kicked.values()))
    print(f"Kept now: {', '.join(f'{value:.3f}' for value in KICKER_MISS_CHANCES)}")
    defended = shares({position: every[position] for position in DEFENDER_POSITIONS})
    print(f"Defenders, {args.first} to {args.last}, the chances to keep:")
    print(", ".join(f"{value:.3f}" for value in defended.values()))
    print(f"The other positions' kept now: {', '.join(f'{value:.3f}' for value in MISS_CHANCES)}")


if __name__ == "__main__":
    main()
