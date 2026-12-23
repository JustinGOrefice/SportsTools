# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how often an NBA team leads by a margin and still loses, for Early Win (#189).

Early Win, which FanDuel and DraftKings both run, pays a moneyline as a win once the team
leads by a margin at any point in the game, or wins at the end.
`src/sportstools/promos/early_win.py` gives the chance a team leads by the margin and
loses, from its fair chance of winning and a swing in points fitted here. This fits the
swing, as a straight line in the margin, on the seasons before --split and checks it on
that season and the ones after, which the fit did not see. Then it fits it again on every
season, which is the figure the tool keeps, and shows how that does on every season by
tenths of the closing chance. It prints only totals, never a game.

    uv run python scripts/early_win.py
    uv run python scripts/early_win.py --data DIR --split 2024-25

It reads two sources, each from the public download its page gives, into --data, by
default the tool's cache directory. Neither is ever committed.

- SportsDataverse's ESPN NBA play-by-play (CC BY 4.0, "Data: SportsDataverse
  (sportsdataverse.org)"): the running score after each play. Its main release,
  `espn_nba_pbp`, has since 2026-12-11 ordered the plays within each second of the clock
  by stats.nba.com's order, so it is partly built on NBA.com, which ROADMAP.md rules out.
  This reads `espn_nba_pbp_pre_order_2026-12`, SportsDataverse's copy of the release taken
  on 2026-12-05 before that change, built from ESPN alone. Its notes call it a copy for
  rolling back that no loader reads, so it may not stay: if it is gone, this says so and
  stops. Its betting lines are never read.
- Bet Better's "Closing odds vs results across 14 sports leagues, 2021-2026" (CC BY 4.0,
  "Bet Better (betbetter.world)", https://doi.org/10.17632/5mygfmbjsj.1): each
  regular-season game's home win chance about 30 minutes before tip-off, with each book's
  margin removed and three books or more averaged, the result and the final score. It is
  read from the dataset page's "Download All" link, and only its NBA file is kept from the
  zip.

The two are joined by the day and the two teams. A game is left out when the play-by-play
has none for the day, when its last score is not the final score, or when its running
score falls at some point, which a score never does. A lead counts at any point,
overtime included.
"""

import argparse
import csv
import math
import zipfile
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sportstools.config import load_settings
from sportstools.promos.early_win import FEWEST_POINTS, MOST_POINTS, lead_and_lose_at

PLAYS_RELEASE = "espn_nba_pbp_pre_order_2026-12"
PLAYS_URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "{release}/play_by_play_{season}.parquet"
)
# ESPN's seasons, by the year each ends.
SEASONS = (2022, 2023, 2024, 2025, 2026)
# Why the play-by-play cannot be read when its release is gone.
PLAYS_GONE = (
    "SportsDataverse's notes call this release a copy for rolling back, so it may have been "
    "deleted. Its main release, espn_nba_pbp, is partly built on NBA.com, which ROADMAP.md "
    "rules out, so it is not read in its place: that is for the owner to decide."
)
# The dataset page's "Download All" link, at Mendeley Data.
CLOSES_URL = "https://data.mendeley.com/public-api/zip/5mygfmbjsj/download/1"
CLOSES_FILE = "nba_2021_2026_closing_prices_vs_results.csv"
SPLIT = "2024-25"

REGULAR_SEASON = 2
REGULATION = 4
# ESPN's name for a team where Bet Better's, which is The Odds API's, differs.
TEAM_NAMES = {"LA Clippers": "Los Angeles Clippers"}
# The All-Star game's teams, which are not teams of the league.
ALL_STARS = ("Team ", "Eastern Conf", "Western Conf")

MARGINS = tuple(range(FEWEST_POINTS, MOST_POINTS + 1))
SHOWN = (5, 10, 15, 20)
# Margins past those fitted, counted to show how few games went that way.
BEYOND = (21, 25, 30)
TENTH = 0.1
BANDS = ((0.0, 0.2), (0.2, 0.35), (0.35, 0.5), (0.5, 0.65), (0.65, 0.8), (0.8, 1.0))
# The swing's line is centred on this margin, and fitted from here.
CENTRE = 10
START = (19.0, 0.0)
STEP = 0.01
CLOSE_ENOUGH = 1e-6
TINY = 1e-12


@dataclass(frozen=True)
class Game:
    """One game's play-by-play: who played, how it ended and the largest lead of each team."""

    day: date
    home: str
    away: str
    home_score: int
    away_score: int
    home_lead: int
    away_lead: int
    # The same, before overtime.
    home_lead_regulation: int
    away_lead_regulation: int
    # Whether the running score fell at some point.
    falls: bool


@dataclass(frozen=True)
class Close:
    """One game of Bet Better's: the home team's closing win chance and the final score."""

    season: str
    day: date
    home: str
    away: str
    home_chance: float
    home_score: int
    away_score: int


@dataclass(frozen=True)
class Side:
    """One team in one game: its closing win chance, its largest lead and the result."""

    season: str
    game: int
    chance: float
    lead: int
    lead_regulation: int
    won: bool

    def event(self, margin: int) -> bool:
        """Whether the team led by `margin` at some point and lost."""
        return self.lead >= margin and not self.won


def team_name(location: str, mascot: str) -> str:
    """A team as Bet Better names it, from ESPN's location and name for it."""
    name = f"{location} {mascot}".strip()
    return TEAM_NAMES.get(name, name)


def download(url: str, path: Path, gone: str = "") -> None:
    """Download a file. `gone` says why, if the file is not there any more."""
    import httpx  # noqa: PLC0415 - only when a file is missing

    print(f"Downloading {url}")
    response = httpx.get(url, follow_redirects=True, timeout=120.0)
    if gone and response.status_code == httpx.codes.NOT_FOUND:
        raise SystemExit(f"{url} is not there any more. {gone}")
    response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)


def fetch(data: Path) -> tuple[list[Path], Path]:
    """The play-by-play files and Bet Better's NBA file, downloaded when missing."""
    plays = []
    for season in SEASONS:
        path = data / PLAYS_RELEASE / f"play_by_play_{season}.parquet"
        if not path.exists():
            download(PLAYS_URL.format(release=PLAYS_RELEASE, season=season), path, PLAYS_GONE)
        plays.append(path)
    return plays, fetch_closes(data)


def fetch_closes(data: Path) -> Path:
    """Bet Better's NBA file, downloaded when missing."""
    closes = data / "bet_better" / CLOSES_FILE
    if not closes.exists():
        archive = data / "bet_better" / "dataset.zip"
        download(CLOSES_URL, archive)
        with zipfile.ZipFile(archive) as opened:
            (name,) = [item for item in opened.namelist() if item.endswith("/" + CLOSES_FILE)]
            closes.write_bytes(opened.read(name))
        archive.unlink()
    return closes


def load_games(paths: Iterable[Path]) -> list[Game]:
    """Each regular-season game in the play-by-play, its plays in ESPN's order."""
    import polars as pl  # noqa: PLC0415 - polars is slow to load

    columns = [
        "game_id",
        "season_type",
        "game_play_number",
        "period_number",
        "game_date",
        "home_team_name",
        "home_team_mascot",
        "away_team_name",
        "away_team_mascot",
        "home_score",
        "away_score",
    ]
    plays = pl.concat([pl.read_parquet(path, columns=columns) for path in paths])
    plays = plays.filter(pl.col("season_type") == REGULAR_SEASON).sort(
        "game_id", "game_play_number"
    )
    margin = pl.col("home_score") - pl.col("away_score")
    regulation = pl.col("period_number") <= REGULATION
    falls = (pl.col("home_score").diff() < 0) | (pl.col("away_score").diff() < 0)
    games = plays.group_by("game_id", maintain_order=True).agg(
        pl.col("game_date").first(),
        pl.col("home_team_name").first(),
        pl.col("home_team_mascot").first(),
        pl.col("away_team_name").first(),
        pl.col("away_team_mascot").first(),
        pl.col("home_score").last(),
        pl.col("away_score").last(),
        margin.max().clip(lower_bound=0).alias("home_lead"),
        (-margin).max().clip(lower_bound=0).alias("away_lead"),
        margin.filter(regulation).max().clip(lower_bound=0).alias("home_lead_regulation"),
        (-margin).filter(regulation).max().clip(lower_bound=0).alias("away_lead_regulation"),
        falls.fill_null(False).any().alias("falls"),
    )
    return [
        Game(
            row["game_date"],
            team_name(row["home_team_name"], row["home_team_mascot"]),
            team_name(row["away_team_name"], row["away_team_mascot"]),
            row["home_score"],
            row["away_score"],
            row["home_lead"],
            row["away_lead"],
            row["home_lead_regulation"] or 0,
            row["away_lead_regulation"] or 0,
            row["falls"],
        )
        for row in games.iter_rows(named=True)
    ]


def load_closes(path: Path) -> list[Close]:
    with path.open(encoding="utf-8", newline="") as opened:
        return [
            Close(
                row["season"],
                date.fromisoformat(row["date_utc"]),
                row["home_team"],
                row["away_team"],
                float(row["home_no_vig_close_prob"]),
                int(row["home_score"]),
                int(row["away_score"]),
            )
            for row in csv.DictReader(opened)
        ]


@dataclass(frozen=True)
class Joined:
    sides: list[Side]
    # Why each of Bet Better's games was left out, and how many.
    left_out: Counter[str]
    # The play-by-play's regular-season games with no game of Bet Better's, by why.
    unmatched: Counter[str]


def join(games: Sequence[Game], closes: Sequence[Close]) -> Joined:
    """Each of Bet Better's games with its play-by-play, by the day and the two teams.

    Bet Better's `date_utc` is the day in the United States, as ESPN's is: every game it
    has matches on the day itself. A game the play-by-play has twice for one day and pair
    of teams is left out as well, since which is which cannot be told.
    """
    by_key: dict[tuple[date, str, str], list[Game]] = {}
    for game in games:
        by_key.setdefault((game.day, game.home, game.away), []).append(game)
    sides: list[Side] = []
    left_out: Counter[str] = Counter()
    used: set[tuple[date, str, str]] = set()
    last_day = max((close.day for close in closes), default=date.min)
    for number, close in enumerate(closes):
        key = (close.day, close.home, close.away)
        found = by_key.get(key, [])
        if not found:
            left_out["no play-by-play for the day and teams"] += 1
            continue
        # Bet Better has it, so its play-by-play is not counted below as a game it lacks.
        used.add(key)
        if len(found) > 1:
            left_out["twice"] += 1
            continue
        (game,) = found
        if (game.home_score, game.away_score) != (close.home_score, close.away_score):
            left_out["last play-by-play score is not the final score"] += 1
            continue
        if game.falls:
            left_out["running score falls at some point"] += 1
            continue
        home_won = close.home_score > close.away_score
        sides += [
            Side(
                close.season,
                number,
                close.home_chance,
                game.home_lead,
                game.home_lead_regulation,
                home_won,
            ),
            Side(
                close.season,
                number,
                1.0 - close.home_chance,
                game.away_lead,
                game.away_lead_regulation,
                not home_won,
            ),
        ]
    return Joined(sides, left_out, unmatched(games, used, last_day))


def unmatched(
    games: Sequence[Game], used: set[tuple[date, str, str]], last_day: date
) -> Counter[str]:
    """The play-by-play's games that Bet Better's file does not have, counted by why."""
    counted: Counter[str] = Counter()
    for game in games:
        if (game.day, game.home, game.away) in used:
            continue
        if game.home.startswith(ALL_STARS) or game.away.startswith(ALL_STARS):
            counted["All-Star games"] += 1
        elif game.day > last_day:
            counted["after Bet Better's last day"] += 1
        else:
            counted["not in Bet Better's file"] += 1
    return counted


# The swing for each margin is a line, `at_centre + per_point * (margin - CENTRE)`.
Line = tuple[float, float]


def swing(line: Line, margin: int) -> float:
    return line[0] + line[1] * (margin - CENTRE)


def chance(side: Side, margin: int, line: Line) -> float:
    return lead_and_lose_at(side.chance, margin, swing(line, margin))


def log_likelihood(sides: Sequence[Side], margin: int, predicted: Iterable[float]) -> float:
    """How likely what happened at `margin` is, given each side's predicted chance of it."""
    total = 0.0
    for side, each in zip(sides, predicted, strict=True):
        expected = min(max(each, TINY), 1.0 - TINY)
        total += math.log(expected if side.event(margin) else 1.0 - expected)
    return total


def at_swing(sides: Sequence[Side], margin: int, spread: float) -> list[float]:
    return [lead_and_lose_at(side.chance, margin, spread) for side in sides]


def _margin_curve(sides: Sequence[Side], margin: int, spread: float) -> tuple[float, float]:
    """The first and second derivatives of one margin's log-likelihood in the swing."""

    low, mid, high = (
        log_likelihood(sides, margin, at_swing(sides, margin, value))
        for value in (spread - STEP, spread, spread + STEP)
    )
    return (high - low) / (2 * STEP), (high - 2 * mid + low) / STEP**2


def fit(sides: Sequence[Side]) -> tuple[Line, list[list[float]]]:
    """The swing's line that makes what happened likeliest over every margin at once, by
    Newton's method, and the second derivatives of the summed log-likelihood there.

    The margins are not independent, as one game's lead counts at every margin up to it,
    so the sum is not a likelihood. It still gives the line, and `errors` gives its
    standard errors from whole games.
    """
    line = START
    hessian = [[0.0, 0.0], [0.0, 0.0]]
    for _ in range(20):
        gradient = [0.0, 0.0]
        hessian = [[0.0, 0.0], [0.0, 0.0]]
        for margin in MARGINS:
            first, second = _margin_curve(sides, margin, swing(line, margin))
            weights = (1.0, float(margin - CENTRE))
            for row in range(2):
                gradient[row] += first * weights[row]
                for column in range(2):
                    hessian[row][column] += second * weights[row] * weights[column]
        step = _solve(hessian, gradient)
        line = (line[0] - step[0], line[1] - step[1])
        if max(abs(step[0]), abs(step[1])) < CLOSE_ENOUGH:
            break
    return line, hessian


def _solve(matrix: Sequence[Sequence[float]], vector: Sequence[float]) -> tuple[float, float]:
    (a, b), (c, d) = matrix
    determinant = a * d - b * c
    return (
        (d * vector[0] - b * vector[1]) / determinant,
        (a * vector[1] - c * vector[0]) / determinant,
    )


def errors(sides: Sequence[Side], line: Line, hessian: Sequence[Sequence[float]]) -> Line:
    """The line's standard errors, with each game's two sides and every margin counted
    together: the inverse of the curvature, around the spread of each game's own pull."""
    pulls: dict[int, list[float]] = {}
    for side in sides:
        pull = pulls.setdefault(side.game, [0.0, 0.0])
        for margin in MARGINS:
            spread = swing(line, margin)
            low, high = (
                log_likelihood([side], margin, at_swing([side], margin, value))
                for value in (spread - STEP, spread + STEP)
            )
            slope = (high - low) / (2 * STEP)
            pull[0] += slope
            pull[1] += slope * (margin - CENTRE)
    meat = [
        [sum(p[row] * p[column] for p in pulls.values()) for column in range(2)] for row in range(2)
    ]
    (a, b), (c, d) = hessian
    determinant = a * d - b * c
    inverse = [[d / determinant, -b / determinant], [-c / determinant, a / determinant]]
    product = [
        [sum(inverse[row][k] * meat[k][column] for k in range(2)) for column in range(2)]
        for row in range(2)
    ]
    variance = [
        [sum(product[row][k] * inverse[k][column] for k in range(2)) for column in range(2)]
        for row in range(2)
    ]
    return math.sqrt(variance[0][0]), math.sqrt(variance[1][1])


def band_of(chance_: float) -> int:
    return next(index for index, (_, high) in enumerate(BANDS) if chance_ < high or high == 1.0)


def check(fitted: Sequence[Side], held_out: Sequence[Side], line: Line) -> list[str]:
    """How the line fitted on `fitted` does on `held_out`, margin by margin."""
    lines = [
        "Margin | events (fit / check) | swing | check: events, model, z | log-likelihood "
        "against a constant rate and a rate by band"
    ]
    totals = Counter[str]()
    for margin in MARGINS:
        rate = sum(side.event(margin) for side in fitted) / len(fitted)
        by_band = _band_rates(fitted, margin)
        events = sum(side.event(margin) for side in held_out)
        expected = [chance(side, margin, line) for side in held_out]
        model = sum(expected)
        error = math.sqrt(sum(each * (1.0 - each) for each in expected))
        own = log_likelihood(held_out, margin, expected)
        flat = log_likelihood(held_out, margin, [rate] * len(held_out))
        banded = log_likelihood(
            held_out, margin, [by_band[band_of(side.chance)] for side in held_out]
        )
        totals["model"] += own
        totals["flat"] += flat
        totals["banded"] += banded
        fit_events = sum(side.event(margin) for side in fitted)
        lines.append(
            f"{margin:>6} | {fit_events:>5} / {events:>5} | {swing(line, margin):5.2f} | "
            f"{events:>5}, {model:7.1f}, {(events - model) / error:+.2f} | "
            f"{own - flat:+7.1f}, {own - banded:+6.1f}"
        )
    lines.append(
        f"Every margin: the model's log-likelihood is {totals['model'] - totals['flat']:+.1f} "
        f"against a constant rate and {totals['model'] - totals['banded']:+.1f} against a rate "
        "by band, each from the fitting seasons."
    )
    for margin in SHOWN:
        lines += calibration(held_out, margin, line, _band_rates(fitted, margin))
    return lines


def _band_rates(sides: Sequence[Side], margin: int) -> list[float]:
    counts = [[0, 0] for _ in BANDS]
    for side in sides:
        band = counts[band_of(side.chance)]
        band[0] += side.event(margin)
        band[1] += 1
    return [events / count if count else 0.0 for events, count in counts]


def calibration(
    sides: Sequence[Side], margin: int, line: Line, fitted_rates: Sequence[float]
) -> list[str]:
    lines = [f"  Up by {margin}, by the team's closing win chance:"]
    squares = 0.0
    for index, (low, high) in enumerate(BANDS):
        band = [side for side in sides if band_of(side.chance) == index]
        happened = sum(side.event(margin) for side in band) / len(band)
        model = sum(chance(side, margin, line) for side in band) / len(band)
        error = math.sqrt(model * (1.0 - model) / len(band))
        squares += ((happened - model) / error) ** 2
        lines.append(
            f"    {low:.2f} to {high:.2f}: {len(band):>5} team-games, happened "
            f"{happened:6.1%}, model {model:6.1%} ± {error:.1%} "
            f"(z {(happened - model) / error:+.2f}), fitting seasons {fitted_rates[index]:6.1%}"
        )
    lines.append(f"    Sum of z squared over {len(BANDS)} bands: {squares:.2f}")
    return lines


def every_season(sides: Sequence[Side], line: Line) -> list[str]:
    """How the figure kept does on every season, by tenths of the team's closing chance,
    with the range of chances measured and how few teams led by more than the margins
    fitted and lost."""
    chances = [side.chance for side in sides]
    lines = [
        f"Closing chances measured: {min(chances):.1%} to {max(chances):.1%}, "
        f"{sum(chance < TENTH for chance in chances)} team-games under {TENTH:.0%}.",
        "Led by more than the margins fitted and lost, every season: "
        + ", ".join(f"{sum(side.event(margin) for side in sides)} at {margin}" for margin in BEYOND)
        + ".",
    ]
    for margin in SHOWN:
        lines.append(f"  Up by {margin}, every season, by tenths of the closing chance:")
        for tenth in range(10):
            band = [side for side in sides if int(side.chance * 10) == tenth]
            if not band:
                continue
            expected = [chance(side, margin, line) for side in band]
            model = sum(expected)
            error = math.sqrt(sum(each * (1.0 - each) for each in expected))
            events = sum(side.event(margin) for side in band)
            lines.append(
                f"    {tenth / 10:.1f} to {(tenth + 1) / 10:.1f}: {len(band):>5} team-games, "
                f"{events:>4} events, model {model:7.1f} (z {(events - model) / error:+.2f})"
            )
    return lines


def overtime(sides: Sequence[Side]) -> str:
    """How many events needed a lead reached only in overtime."""
    counts = [
        sum(
            side.lead >= margin and side.lead_regulation < margin and not side.won for side in sides
        )
        for margin in SHOWN
    ]
    shown = ", ".join(f"{count} at {margin}" for count, margin in zip(counts, SHOWN, strict=True))
    return f"Events whose lead was reached only in overtime: {shown}."


def summary(joined: Joined, closes: Sequence[Close]) -> list[str]:
    games = len(joined.sides) // 2
    lines = [
        f"Bet Better's NBA games: {len(closes):,}. Kept: {games:,} ({games / len(closes):.2%}).",
        *(f"  Left out, {why}: {count}" for why, count in sorted(joined.left_out.items())),
        "Play-by-play regular-season games with no game of Bet Better's:",
        *(f"  {why}: {count}" for why, count in sorted(joined.unmatched.items())),
    ]
    by_season = Counter(side.season for side in joined.sides)
    lines.append(
        "Kept by season: "
        + ", ".join(f"{season} {count // 2:,}" for season, count in sorted(by_season.items()))
    )
    won = sum(side.won for side in joined.sides) / len(joined.sides)
    favourites = [side for side in joined.sides if side.chance > 0.5]  # noqa: PLR2004
    lines.append(
        f"Favourites won {sum(side.won for side in favourites) / len(favourites):.1%} where "
        f"their closing chances averaged "
        f"{sum(side.chance for side in favourites) / len(favourites):.1%} ({won:.0%} of sides won)."
    )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, help="where the downloads are kept")
    parser.add_argument("--split", default=SPLIT, help="the first season checked, as 2024-25")
    args = parser.parse_args()
    data = args.data or load_settings().cache_dir / "early-win"
    plays, closes_path = fetch(data)
    closes = load_closes(closes_path)
    joined = join(load_games(plays), closes)
    lines = summary(joined, closes)
    fitted = [side for side in joined.sides if side.season < args.split]
    held_out = [side for side in joined.sides if side.season >= args.split]
    lines.append(
        f"Fitted on {len(fitted) // 2:,} games before {args.split}, checked on "
        f"{len(held_out) // 2:,} from it on."
    )
    line, hessian = fit(fitted)
    low, high = errors(fitted, line, hessian)
    lines.append(
        f"Fitting seasons: swing {line[0]:.3f} ± {low:.3f} at a margin of {CENTRE}, "
        f"{line[1]:+.4f} ± {high:.4f} a point."
    )
    lines += check(fitted, held_out, line)
    every, curvature = fit(joined.sides)
    low, high = errors(joined.sides, every, curvature)
    lines.append(
        f"Every season, the figure kept: swing {every[0]:.3f} ± {low:.3f} at a margin of "
        f"{CENTRE}, {every[1]:+.4f} ± {high:.4f} a point."
    )
    lines += every_season(joined.sides, every)
    lines.append(overtime(joined.sides))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
