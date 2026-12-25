# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how an NBA game's side goes with its total, without past spreads and totals (#188).

`sportstools promos` lists same-game parlays of a game's side with its total from the legs'
own chances and the link between the margin and the points, `SIDE_TOTAL_LINKS` in
`src/sportstools/promos/same_game.py`. For the NFL and the college sports that link was
measured on past spreads and totals. No source allowed so far has them for the NBA, so this
puts two figures in their place. On 2026-12-23 the owner said yes to measuring it on the free
data already allowed, a weaker method than closing lines; the two figures were Claude's choice
in building it. The report says beside every NBA parlay that the method is weaker.

- The spread is worked out from the game's closing win chance: the expected margin is the
  point of the normal curve that gives that chance, times a number of points.
- The total is what a game of these two teams typically comes to: the average of the
  season's other games, moved by how far each team's other games came from it. A game's own
  score is taken out before its total is worked out, so it never counts towards it. With
  --earlier only the games before it count, as they were all a book could know.

The points for the margin, how much of the teams' difference to keep and the level that
puts half the games over are fitted on other seasons than the game's own, and never on one
after --split for a season up to it. Then the link is fitted and checked as
`college_same_game.py` does it, in bands of the spread set beforehand: fitted on the
seasons up to --split, checked on the ones after, and 0 where it is within two standard
errors of 0 or the later seasons agree with it less than with 0. A band whose link does not
hold but is two standard errors or more from 0 on every season leans that way.

    uv run python scripts/nba_same_game.py
    uv run python scripts/nba_same_game.py --earlier
    uv run python scripts/nba_same_game.py --sport nfl
    uv run python scripts/nba_same_game.py --sport ncaab
    uv run python scripts/nba_same_game.py --sport ncaaf

The other sports are the test of the method. Their spreads and totals are known, so each
game's link is measured twice, on the known lines and on the figures put in their place, and
the two are set side by side. The NFL has no link to find. College football has a strong one
past 21 points and college basketball leans in several bands, so they show whether the
method would find one.

It prints only totals, never a game. It reads:

- For the NBA, Bet Better's "Closing odds vs results across 14 sports leagues, 2021-2026"
  (CC BY 4.0, "Bet Better (betbetter.world)", https://doi.org/10.17632/5mygfmbjsj.1): each
  regular-season game's home win chance about 30 minutes before tip-off and its score, from
  --data, where `early_win.py` keeps it, or downloaded when missing.
- For the NFL, nflverse's public schedules (CC BY 4.0), regular season only.
- For the college sports, the answers `college_same_game.py --fetch` kept, whose lines are
  of unknown timing. This makes no call of its own.

Nothing it reads is ever committed. The favourite winning by less than the points cannot be
checked this way, since the spread comes from the win chance itself.
"""

import argparse
import math
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache, partial
from itertools import groupby
from pathlib import Path
from typing import Any

from college_same_game import (
    COVER,
    EVEN,
    SPORTS,
    WIN,
    BandLink,
    Dropped,
    Fetcher,
    Fitted,
    Game,
    _teams_kept,
    _win,
    band,
    band_link,
    band_name,
    fit,
    links,
    print_links,
    raw_games,
)
from early_win import Close, fetch_closes, load_closes

from sportstools.config import load_settings
from sportstools.odds.maths import decimal_from_american, fair_probabilities

# The fewest other games each team must have for its typical total to be worked out.
FEWEST = 5
# A link is told from 0 by this many standard errors.
ERRORS = 2.0
# How far either side of 0 a game's pull on the link is taken.
STEP = 0.01

_NORMAL = statistics.NormalDist()


@dataclass(frozen=True)
class Sport:
    name: str
    # The last season the link is fitted on; the ones after check it.
    split: int
    # The top of each band of the spread, the last unbounded.
    edges: tuple[float, ...]


SPORTS_READ = {
    # College basketball's bands, but one past 15 points in place of two, since few NBA
    # favourites give as many. The split is `early_win.py`'s: it checks 2024-25 on.
    "nba": Sport("the NBA", 2023, (5.0, 10.0, 15.0, math.inf)),
    # `same_game_link.py`'s bands and `same_game_three_legs.py`'s split.
    "nfl": Sport("the NFL", 2015, (3.5, 7.0, math.inf)),
    "ncaab": Sport("college basketball", SPORTS["ncaab"].split, SPORTS["ncaab"].edges),
    "ncaaf": Sport("college football", SPORTS["ncaaf"].split, SPORTS["ncaaf"].edges),
}
# nflverse's schedules carry moneylines from 2006.
NFL_SEASONS = range(2006, 2026)


@dataclass(frozen=True)
class Played:
    """A finished game."""

    season: int
    # A day that sorts, such as 2030-01-06.
    day: str
    home: str
    away: str
    home_score: float
    away_score: float
    # The home team's closing win chance. A game without one still counts towards its
    # teams' typical totals.
    chance: float | None
    # Where the lines are known: the points the home team is expected to win by, and the
    # total.
    spread: float | None = None
    line: float | None = None

    @property
    def points(self) -> float:
        return self.home_score + self.away_score

    @property
    def margin(self) -> float:
        return self.home_score - self.away_score


@dataclass(frozen=True)
class Typical:
    """What the season's other games say a game's total would be."""

    # The average total of the season's other games.
    league: float
    # How far the average total of each team's other games is from that, added together.
    teams: float


@dataclass
class Tally:
    """A season's totals, added up for the league and for each team."""

    points: float = 0.0
    games: int = 0
    team_points: Counter[str] = field(default_factory=Counter)
    team_games: Counter[str] = field(default_factory=Counter)

    def add(self, game: Played, times: int = 1) -> None:
        """Count a game in, or with `times` at -1 take it out again."""
        self.points += times * game.points
        self.games += times
        for team in (game.home, game.away):
            # A total is a whole number, so taking one out leaves exactly the others.
            self.team_points[team] += times * int(game.points)
            self.team_games[team] += times

    def typical(self, game: Played) -> Typical | None:
        """A game's typical total from the games counted, or None with too few of them."""
        counts = [self.team_games[team] for team in (game.home, game.away)]
        if min(counts) < FEWEST:
            return None
        league = self.points / self.games
        averages = [
            self.team_points[team] / count
            for team, count in zip((game.home, game.away), counts, strict=True)
        ]
        return Typical(league, sum(averages) - 2.0 * league)


def typical(games: Sequence[Played], *, earlier: bool = False) -> dict[int, Typical]:
    """Each game's typical total, by its place in `games`, from the season's other games:
    every one, or with `earlier` those of the days before it."""
    found: dict[int, Typical | None] = {}
    for season in sorted({game.season for game in games}):
        chosen = [index for index, game in enumerate(games) if game.season == season]
        if earlier:
            found |= _from_days_before(games, chosen)
        else:
            found |= _from_the_others(games, chosen)
    return {index: mine for index, mine in found.items() if mine is not None}


def _from_the_others(games: Sequence[Played], chosen: Sequence[int]) -> dict[int, Typical | None]:
    tally = Tally()
    for index in chosen:
        tally.add(games[index])
    found = {}
    for index in chosen:
        # The game's own score comes out before its total is worked out, and goes back after.
        tally.add(games[index], -1)
        found[index] = tally.typical(games[index])
        tally.add(games[index])
    return found


def _from_days_before(games: Sequence[Played], chosen: Sequence[int]) -> dict[int, Typical | None]:
    tally = Tally()
    found: dict[int, Typical | None] = {}
    in_order = sorted(chosen, key=lambda index: games[index].day)
    for _, day in groupby(in_order, key=lambda index: games[index].day):
        today = list(day)
        found |= {index: tally.typical(games[index]) for index in today}
        for index in today:
            tally.add(games[index])
    return found


@dataclass(frozen=True)
class Scales:
    """How a win chance becomes a margin and a typical total becomes a line."""

    # The points of margin for one step of the normal curve.
    margin: float
    # How much of the teams' difference from the league to keep.
    teams: float
    # The points that put half the games over.
    level: float

    def spread(self, chance: float) -> float:
        """The points a team with this chance is expected to win by."""
        return self.margin * _NORMAL.inv_cdf(chance)

    def line(self, mine: Typical) -> float:
        return mine.league + self.teams * mine.teams + self.level


def scales(games: Sequence[tuple[Played, float, Typical]]) -> Scales:
    """The scales that fit these games, each with its win chance and typical total: the
    margin and the teams' share by least squares, and the level by the middle game."""
    steps = [_NORMAL.inv_cdf(chance) for _, chance, _ in games]
    margin = sum(step * game.margin for step, (game, _, _) in zip(steps, games, strict=True))
    margin /= sum(step * step for step in steps)
    apart = [mine.teams for _, _, mine in games]
    above = [game.points - mine.league for game, _, mine in games]
    middle, level = statistics.fmean(apart), statistics.fmean(above)
    share = sum((x - middle) * (y - level) for x, y in zip(apart, above, strict=True))
    share /= sum((x - middle) ** 2 for x in apart)
    return Scales(
        margin,
        share,
        statistics.median(y - share * x for x, y in zip(apart, above, strict=True)),
    )


@dataclass(frozen=True)
class Pair:
    """One game from the favourite's side, with the figures put in place of its spread and
    total, and with the lines themselves where they are known."""

    placed: Game
    known: Game | None


def pairs(
    games: Sequence[Played], split: int, *, earlier: bool = False
) -> tuple[list[Pair], dict[int, Scales]]:
    """The games that can be measured, and the scales each season's were worked out with.

    A season's scales come from the other seasons up to the split, so a game's own score
    counts in neither its spread nor its total, and nothing after the split reaches the
    seasons the link is fitted on.
    """
    usable = [
        (game, game.chance, mine)
        for index, mine in typical(games, earlier=earlier).items()
        if (game := games[index]).chance is not None and game.chance != EVEN
    ]
    seasons = sorted({game.season for game, _, _ in usable})
    fitted = {
        season: scales(
            [each for each in usable if each[0].season <= split and each[0].season != season]
        )
        for season in seasons
    }
    found = []
    for game, chance, mine in usable:
        scale = fitted[game.season]
        side = 1.0 if chance > EVEN else -1.0
        win = max(chance, 1.0 - chance)

        def seen(
            spread: float, line: float, game: Played = game, side: float = side, win: float = win
        ) -> Game:
            return Game(game.season, False, spread, game.margin * side, game.points, line, win)

        known = None
        if game.spread is not None and game.line is not None:
            known = seen(game.spread * side, game.line)
        found.append(Pair(seen(scale.spread(win), scale.line(mine)), known))
    return found, fitted


def verdict(item: BandLink) -> str:
    """What the rules make of a link: it holds, it leans, or it is 0."""
    if item.before:
        return "holds"
    return "leans" if abs(item.every) >= ERRORS * item.every_error else "0"


def whole(games: Sequence[Game], on: Fitted) -> tuple[float, float, int]:
    """The link on all the games at once, with its standard error and how many counted."""
    counts = on.counts(games)
    return (*fit(partial(on.likelihood, counts)), counts.total())


def seasons_error(alone: Sequence[tuple[float, float]]) -> float:
    """A link's standard error as far as the seasons differ, from each season's own link and
    error. It is larger than the error over all their games where they differ by more than
    chance would have them."""
    weights = [1.0 / error**2 for _, error in alone]
    middle = sum(weight * link for weight, (link, _) in zip(weights, alone, strict=True))
    middle /= sum(weights)
    apart = sum(
        (weight * (link - middle)) ** 2 for weight, (link, _) in zip(weights, alone, strict=True)
    )
    return math.sqrt(apart * len(alone) / (len(alone) - 1)) / sum(weights)


def at_worst(link: float, error: float) -> float:
    """How often two even chances counted as unrelated, 25% together, would both land if the
    link were two standard errors from the one measured, whichever way is further from 0.
    With an error of 0 it is the link measured itself, on the legs it makes less likely."""
    furthest = min(abs(link) + ERRORS * error, 1.0)
    return EVEN * EVEN - math.asin(furthest) / (2.0 * math.pi)


def every_game(games: Sequence[Game], split: int) -> None:
    """The link with every game in one band, and on each season alone."""
    print("Every game in one band, and each season alone:")
    for on in (COVER, WIN):
        found = band_link("every game", games, split, on)
        print(
            f"  {on.name}: {found.fitted:+.3f} ± {found.error:.3f} to the split, log-likelihood "
            f"{found.gain:+.2f} after it, {found.every:+.3f} ± {found.every_error:.3f} on every "
            f"season over {found.games_before + found.games_after:,}: {verdict(found)}"
        )
        alone = {
            season: whole([game for game in games if game.season == season], on)[:2]
            for season in sorted({game.season for game in games})
        }
        said = [f"{season} {value:+.3f} ± {error:.3f}" for season, (value, error) in alone.items()]
        print(f"    {', '.join(said)}")
        if on is COVER:
            differ = seasons_error(list(alone.values()))
            print(
                f"    Where the link measured makes them less likely, a spread and a total counted "
                f"at 25.0% together would land {at_worst(found.every, 0.0):.1%}. Two standard "
                f"errors the wrong way, {at_worst(found.every, found.every_error):.1%}, or "
                f"{at_worst(found.every, differ):.1%} with an error of ± {differ:.3f}, as far as "
                "the seasons differ."
            )


# The ways a side can win, from the favourite's side.
SIDES: tuple[tuple[str, Callable[[Game], bool]], ...] = (
    ("favourite covers", lambda game: game.margin > game.spread),
    ("underdog covers", lambda game: game.margin < game.spread),
    ("favourite wins", lambda game: game.margin > 0),
    ("underdog wins", lambda game: game.margin < 0),
)


def landed(games: Sequence[Game]) -> None:
    """How often each side won with each total, against how often each of the two did.

    What is expected comes from how often each won, not from its chance: a favourite that
    covered in more than half the games did so with both totals, which is not a link.
    """
    print("Each side with each total, on every season, against how often each of the two won:")
    for name, won in SIDES:
        side = sum(won(game) for game in games) / len(games)
        for total in ("over", "under"):
            went = [(game.points > game.line) == (total == "over") for game in games]
            points = sum(went) / len(games)
            both = sum(won(game) and there for game, there in zip(games, went, strict=True))
            expected = side * points * len(games)
            error = math.sqrt(expected * (1.0 - side) * (1.0 - points))
            print(
                f"  {name + ', ' + total:<24} {both:>6,} games, expected {expected:9,.1f} "
                f"({(both - expected) / error:+.2f} standard errors)"
            )


def pull(on: Fitted) -> Callable[[Game], tuple[float, float]]:
    """How far one game pulls the link from 0, and how firmly it holds it there: the first
    derivative of its log-likelihood at 0, and the second turned over."""

    @cache
    def of_cell(cell: Any) -> tuple[float, float]:
        low, middle, high = (on.likelihood({cell: 1}, value) for value in (-STEP, 0.0, STEP))
        return (high - low) / (2.0 * STEP), (2.0 * middle - high - low) / STEP**2

    def of_game(game: Game) -> tuple[float, float]:
        # A push counts nowhere.
        cells = list(on.counts([game]))
        return of_cell(cells[0]) if cells else (0.0, 0.0)

    return of_game


def apart(found: Sequence[tuple[Game, Game]], on: Fitted) -> float:
    """The standard error of the difference between two links measured on the same games.

    Most games land the same way on both, so it is far smaller than either link's own error.
    Each link is about the sum of its games' pulls over how firmly they hold it, so the
    difference is a sum over games as well.
    """
    of_game = pull(on)
    first = [of_game(one) for one, _ in found]
    second = [of_game(other) for _, other in found]
    firm = [sum(hold for _, hold in each) for each in (first, second)]
    gaps = [
        one / firm[0] - other / firm[1] for (one, _), (other, _) in zip(first, second, strict=True)
    ]
    return math.sqrt(len(gaps)) * statistics.pstdev(gaps)


def side_by_side(found: Sequence[Pair], edges: Sequence[float], split: int) -> None:
    """For a sport whose lines are known: the link measured on them against the link
    measured on the figures put in their place, on the same games and in the same bands."""
    both = [(pair.known, pair.placed) for pair in found if pair.known is not None]
    print(
        "The same games on the known lines and on the figures in their place, in bands of the "
        "spread worked out:"
    )
    spreads = [placed.spread - known.spread for known, placed in both]
    totals = [placed.line - known.line for known, placed in both]
    print(
        f"  The spread worked out misses the known one by {statistics.pstdev(spreads):.1f} "
        f"points and the typical total the known one by {statistics.pstdev(totals):.1f} "
        "(standard deviations)."
    )
    groups = [("every game", both)]
    for index in range(len(edges)):
        part = [each for each in both if band(each[1], edges) == index]
        groups.append((band_name(index, edges), part))
    for on in (COVER, WIN):
        print(f"  {on.name}, on every season:")
        for name, part in groups:
            known = band_link(name, [one for one, _ in part], split, on)
            placed = band_link(name, [other for _, other in part], split, on)
            print(
                f"    {name:<14} known {known.every:+.3f} ± {known.every_error:.3f} "
                f"({verdict(known)}), in its place {placed.every:+.3f} ± "
                f"{placed.every_error:.3f} ({verdict(placed)}), apart by "
                f"{placed.every - known.every:+.3f} ± {apart(part, on):.3f} over {len(part):,}"
            )


def report(sport: Sport, games: Sequence[Played], *, earlier: bool = False) -> None:
    found, fitted = pairs(games, sport.split, earlier=earlier)
    placed = [pair.placed for pair in found]
    counted = Counter(game.season for game in placed)
    which = "the season's games before it" if earlier else "the season's other games"
    print(
        f"{sport.name[0].upper()}{sport.name[1:]}: {len(placed):,} games of {len(games):,}, "
        f"each with a typical total from {which}. By season: "
        + ", ".join(f"{season} {count:,}" for season, count in sorted(counted.items()))
        + "."
    )
    print(
        "The rest have no favourite to tell, or a team with too few other games. Each season's "
        "scales, from the other seasons up to the split:"
    )
    for season, scale in fitted.items():
        print(
            f"  {season}: {scale.margin:.2f} points of margin a step, {scale.teams:.2f} of the "
            f"teams' difference, {scale.level:+.2f} points"
        )
    print(
        f"Standard deviations: the margin from the spread worked out "
        f"{statistics.pstdev(game.margin - game.spread for game in placed):.2f}, the points from "
        f"the typical total {statistics.pstdev(game.points - game.line for game in placed):.2f}, "
        f"the points alone {statistics.pstdev(game.points for game in placed):.2f}."
    )
    print()
    for on in (COVER, WIN):
        measured = links(placed, sport.edges, sport.split, on)
        print_links(measured, placed, sport.split, on)
        print("  By the rules: " + ", ".join(verdict(item) for item in measured))
    print()
    every_game(placed, sport.split)
    print()
    landed(placed)
    if any(pair.known is not None for pair in found):
        print()
        side_by_side(found, sport.edges, sport.split)


def nba_games(closes: Iterable[Close]) -> list[Played]:
    """Bet Better's games. A season is named for the year it starts in."""
    return [
        Played(
            int(close.season[:4]),
            close.day.isoformat(),
            close.home,
            close.away,
            close.home_score,
            close.away_score,
            close.home_chance,
        )
        for close in closes
    ]


def nfl_games(rows: Iterable[Mapping[str, Any]]) -> list[Played]:
    """The regular season's finished games, each with its win chance where both moneylines
    are given and its spread agrees with them on the favourite."""
    found = []
    for row in rows:
        if row["game_type"] != "REG" or row["home_score"] is None or row["away_score"] is None:
            continue
        chance = None
        prices = [row["home_moneyline"], row["away_moneyline"]]
        if None not in (*prices, row["spread_line"], row["total_line"]):
            chance = fair_probabilities(
                [decimal_from_american(float(price)) for price in prices], "power"
            )[0]
            # nflverse's spread_line is the home team's expected margin. A tie is left out,
            # as a moneyline on one is settled by each book's own rules.
            agreed = (chance - EVEN) * row["spread_line"] > 0
            if not agreed or row["home_score"] == row["away_score"]:
                chance = None
        found.append(
            Played(
                row["season"],
                str(row["gameday"]),
                row["home_team"],
                row["away_team"],
                row["home_score"],
                row["away_score"],
                chance,
                row["spread_line"],
                row["total_line"],
            )
        )
    return found


def college_games(
    raw: Iterable[Mapping[str, Any]], provider: str, teams: str | None
) -> list[Played]:
    """The games `college_same_game.py` fetched, each with its win chance where the
    provider has all three markets and its spread agrees with its moneylines."""
    dropped = Dropped()
    found = []
    for row in raw:
        home, away = row.get("homeScore"), row.get("awayScore")
        # A game with no score, or 0-0 for one not played, and in football one with a team
        # from outside FBS, as that script leaves them out.
        if home is None or away is None or home == away:
            continue
        if teams is not None and not _teams_kept(row, teams, dropped):
            continue
        line = next((item for item in row["lines"] if item["provider"] == provider), None)
        chance = spread = total = None
        if line is not None and line.get("spread") and line.get("overUnder") is not None:
            # The site's spread is the points the home team is given.
            spread, total = -float(line["spread"]), float(line["overUnder"])
            win = _win(line, home_favoured=spread > 0, dropped=dropped)
            if win is not None:
                chance = win if spread > 0 else 1.0 - win
        found.append(
            Played(
                int(row["season"]),
                str(row["startDate"])[:10],
                str(row["homeTeamId"]),
                str(row["awayTeamId"]),
                float(home),
                float(away),
                chance,
                spread,
                total,
            )
        )
    return found


def read(sport: str, data: Path | None) -> list[Played]:
    """The sport's finished games, from where the other scripts keep them."""
    kept = load_settings().cache_dir
    if sport == "nba":
        return nba_games(load_closes(fetch_closes(data or kept / "early-win")))
    if sport == "nfl":
        import nflreadpy  # noqa: PLC0415 - polars is slow to load

        return nfl_games(nflreadpy.load_schedules(list(NFL_SEASONS)).iter_rows(named=True))
    college = SPORTS[sport]
    fetcher = Fetcher(college, (data or kept) / college.folder, None, 0, 0)
    raw, missing = raw_games(college, range(college.first, college.last + 1), fetcher)
    if missing:
        sys.exit(
            f"{missing} queries are not cached: run scripts/college_same_game.py --sport "
            f"{sport} --fetch first."
        )
    return college_games(raw, college.provider, college.teams)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sport", choices=sorted(SPORTS_READ), default="nba")
    parser.add_argument(
        "--earlier", action="store_true", help="typical totals from the games before each"
    )
    parser.add_argument("--data", type=Path, help="where the files read are kept")
    args = parser.parse_args()
    report(SPORTS_READ[args.sport], read(args.sport, args.data), earlier=args.earlier)


if __name__ == "__main__":
    main()
