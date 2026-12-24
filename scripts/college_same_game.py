# ruff: noqa: T201 - a script whose output is what it prints
"""Measure same-game parlays of a college game's moneyline, spread and total (issue #188).

`sportstools promos` lists same-game parlays of a game's side with its total, a moneyline
with a spread, and all three, from the legs' own chances and the link between the margin
and the points, `SIDE_TOTAL_LINKS` in `src/sportstools/promos/same_game.py`. For the NFL
`same_game_link.py`, `same_game_sides.py` and `same_game_three_legs.py` measured those on
nflverse's schedules. This does the same for college basketball (`--sport ncaab`, from
CollegeBasketballData) and college football (`--sport ncaaf`, from CollegeFootballData),
each on its own. It prints only totals, never a game.

    uv run python scripts/college_same_game.py --sport ncaab --fetch --env-file .env
    uv run python scripts/college_same_game.py --sport ncaab
    uv run python scripts/college_same_game.py --sport ncaaf --teams other
    uv run python scripts/college_same_game.py --sport ncaab --provider consensus --split 2020

Each site's `/lines` operation gives every game's final score with each provider's spread,
total and moneylines. The lines are of unknown timing: neither site documents them as
closing lines, and CollegeBasketballData's coverage page says a spread it keeps "may differ
from the opening or closing line". So everything measured here rests on lines taken at an
unknown time. One provider is read for a sport, `--provider`, by default the one with
moneylines in the most seasons, and the others can be read to compare. The lines carry no
price for either side of a spread or a total, so each side counts as an even chance, as a
book prices both sides alike. The moneylines' margin is taken out by the power method, as
the tool does.

The data is fetched only with `--fetch`, with the owner's own key, `CFBD_API_KEY`, read
from the environment or from `--env-file` and never printed. Both sites draw on one
allowance of calls a month. Before its first call a run asks the site's `/info`, which
costs none, how many are left, and it stops once fewer than `--keep` are left or it has
made `--most-calls` calls. It keeps every answer in the tool's cache directory, outside
the repository, where later runs read it for nothing, so a season not yet over is refused:
its answers would be kept as if complete. Without `--fetch` a run reads the cache alone.
The sites' terms let a user keep what was fetched privately and forbid publishing it, so
nothing fetched is committed: only figures fitted on it.

Postseason games, bowls and tournaments among them, count like any other game. In college
football only games between two FBS teams are read, unless `--teams` says otherwise: a
game with a team from outside FBS, mostly an FCS team visiting early in the season, links
its margin and points more strongly, so it is read apart (`--teams other`). A game is left
out with no score (or 0-0, a game not played), no line from the provider, no spread or
total, a spread of 0, or a push on a leg being measured. Its moneylines are left out, and
the game kept for the side with the total, where they are missing or make the other team
the favourite, a sign that they and the spread were taken at different times. Each count
is printed.

A game's margin and its points are linked differently by how far apart the teams are, so
the link is measured in bands of the spread, fixed for each sport beforehand: 5 points
wide in basketball and a touchdown wide in football. For each band it prints:

- The side with the total, as `same_game_link.py` does: the correlation of the favourite
  covering, or winning, with the over, each counted as won or lost (phi).
- The link itself: the latent correlation of the favourite's margin with the points, as the
  tool takes it, fitted on the favourite covering with the over on the seasons up to
  `--split` and checked on the seasons after, which the fit did not see. A link within two
  standard errors of 0, or that the unseen seasons agree with less than with 0, is 0, as
  the NFL's measurements had it. A band that holds is fitted again on every season.
- The moneyline with the total: the same link fitted and checked the same way on the
  favourite winning with the over, from each game's moneyline. Where this one holds, the
  tool counts it for a team winning (`Band.winning` in `same_game.py`). Where the spread's
  holds and this one does not follow it, a moneyline goes with the total only beside its
  own spread (`Band.moneyline`).
- The moneyline with the spread, as `same_game_sides.py` does: how often both won against
  the chance `sides_chance` works out and the chances multiplied, on half-point spreads.
  The favourite's moneyline with the underdog's spread, a narrow win, has a chance of the
  two legs' added less 1, so a small error in either moves it most. So it is set against
  its chance again as a share of it, on the seasons to the split, the ones after and all
  of them, and with each total. In college football that is done apart up to 14 points
  and past them, where the first run showed that it differs. `NARROW_WINS` has the shares
  the tool counts it at.
- Three legs, as `same_game_three_legs.py` does: the six moneyline, spread and total
  parlays of each game after the split, at the links fitted before it and kept, and at 0.
  Those seasons also chose which bands keep a link, so this is no check apart from the
  link's own: it shows how the six parlays land.
"""

import argparse
import json
import math
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

import httpx

from sportstools.config import load_settings, read_env_file
from sportstools.odds.maths import decimal_from_american, fair_probabilities
from sportstools.promos.copula import rectangle

# The key, one for both sites. It is read here and sent only in the Authorization header.
KEY = "CFBD_API_KEY"
# A run makes at most this many calls, and stops once an answer says fewer than `KEEP`
# are left in the month's allowance, which both sites share.
MOST_CALLS = 150
KEEP = 450
# Basketball's `/lines` returns at most this many games, so a slice that fills it is split.
MOST_GAMES = 3000
TIMEOUT = 60.0
# A side of a spread or a total, which the lines carry no price for, is an even chance.
EVEN = 0.5
# The link is fitted inside this range.
LIMIT = 0.9
STEPS = 60


@dataclass(frozen=True)
class Sport:
    name: str
    host: str
    # The folder in the cache its answers are kept in.
    folder: str
    first: int
    last: int
    split: int
    provider: str
    # The top of each band of the spread, the last unbounded.
    edges: tuple[float, ...]
    # The queries, one call each, that fetch a season.
    queries: Callable[[int], list[dict[str, str]]]
    # The day after a season's last game.
    ends: Callable[[int], date]
    # Which games are read by default, by the teams' division: see `TEAMS`. None where the
    # site gives no division.
    teams: str | None = None
    # The top of each range of the spread a narrow win's share is worked out in.
    narrow: tuple[float, ...] = (math.inf,)


def _basketball_queries(season: int) -> list[dict[str, str]]:
    """A basketball season by month, since one call returns at most `MOST_GAMES` games.
    A season is named for the year it ends in."""
    edges = [
        f"{season - 1}-10-01",
        f"{season - 1}-12-01",
        f"{season}-01-01",
        f"{season}-02-01",
        f"{season}-03-01",
        f"{season}-05-01",
    ]
    return [
        {
            "season": str(season),
            "startDateRange": f"{start}T00:00:00Z",
            "endDateRange": f"{end}T00:00:00Z",
        }
        for start, end in pairwise(edges)
    ]


def _basketball_end(season: int) -> date:
    """A basketball season ends with its tournaments, before May."""
    return date(season, 5, 1)


def _football_queries(season: int) -> list[dict[str, str]]:
    """A football season, its bowls apart. A season is named for the year it starts in."""
    return [
        {"year": str(season), "seasonType": "regular"},
        {"year": str(season), "seasonType": "postseason"},
    ]


def _football_end(season: int) -> date:
    """A football season ends with its bowls, before February."""
    return date(season + 1, 2, 1)


# The games read by the teams' division, as CollegeFootballData gives it: between two FBS
# teams, with a team from outside FBS, or every game.
FBS = "fbs"
TEAMS = (FBS, "other", "all")


SPORTS = {
    # teamrankings has all three markets from 2013 to 2023, the most seasons of any
    # provider. consensus has them from 2018 to 2023, and ESPN BET from 2023.
    "ncaab": Sport(
        "college basketball",
        "api.collegebasketballdata.com",
        "collegebasketballdata",
        2013,
        2023,
        2018,
        "teamrankings",
        (5.0, 10.0, 15.0, 20.0, math.inf),
        _basketball_queries,
        _basketball_end,
    ),
    # Bovada has moneylines from 2021 and spreads and totals from 2019, the most seasons
    # of any provider with moneylines. consensus and teamrankings have only spreads and
    # totals, from 2013 to 2022 or 2023.
    "ncaaf": Sport(
        "college football",
        "api.collegefootballdata.com",
        "collegefootballdata",
        2019,
        2025,
        2022,
        "Bovada",
        (7.0, 14.0, 21.0, math.inf),
        _football_queries,
        _football_end,
        FBS,
        (14.0, math.inf),
    ),
}


class OutOfCallsError(Exception):
    """The run has made as many calls as it may, or the site refused one."""


@dataclass
class Fetcher:
    """Reads each query's answer from the cache, or with `key` from the site, and keeps it."""

    sport: Sport
    folder: Path
    key: str | None = field(repr=False)
    most_calls: int
    keep: int
    calls: int = 0
    remaining: int | None = None
    client: httpx.Client | None = field(default=None, repr=False)

    def get(self, query: Mapping[str, str]) -> list[dict[str, Any]] | None:
        """The games the query answers, or None when they are not cached and may not be
        fetched."""
        path = self.folder / _file_name(query)
        if path.exists():
            return _read(path)
        if self.key is None:
            return None
        if self.calls >= self.most_calls:
            raise OutOfCallsError(f"stopped at {self.calls} calls, the most for one run")
        if self.client is None:
            self.client = httpx.Client(
                headers={"Authorization": f"Bearer {self.key}", "Accept": "application/json"},
                timeout=TIMEOUT,
            )
            self.remaining = self._balance(self.client)
        if self.remaining is not None and self.remaining < self.keep:
            raise OutOfCallsError(f"stopped with {self.remaining} calls left this month")
        # Counted before it is sent, so a call that fails on the way counts too.
        self.calls += 1
        response = self.client.get(f"https://{self.sport.host}/lines", params=dict(query))
        left = response.headers.get("X-CallLimit-Remaining", "")
        if left.isdigit():
            self.remaining = int(left)
        if response.status_code != httpx.codes.OK:
            raise OutOfCallsError(f"the site answered {response.status_code}")
        found = response.json()
        if not isinstance(found, list):
            raise OutOfCallsError("the site answered with something other than a list of games")
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(response.content)
        partial.replace(path)
        return found

    def _balance(self, client: httpx.Client) -> int:
        """The calls left this month, from `/info`, which the sites document as costing
        none."""
        response = client.get(f"https://{self.sport.host}/info")
        if response.status_code != httpx.codes.OK:
            raise OutOfCallsError(f"/info answered {response.status_code}")
        found = response.json()
        left = found.get("remainingCalls") if isinstance(found, dict) else None
        if not isinstance(left, int | float):
            raise OutOfCallsError("/info did not say how many calls are left this month")
        return int(left)

    def close(self) -> None:
        if self.client is not None:
            self.client.close()


def _file_name(query: Mapping[str, str]) -> str:
    parts = [f"{name}={query[name]}" for name in sorted(query)]
    return "lines_" + "_".join(parts).replace(":", "").replace("-", "") + ".json"


def _read(path: Path) -> list[dict[str, Any]]:
    found = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(found, list):
        sys.exit(f"{path.name} in the cache is not a list of games")
    return found


def raw_games(sport: Sport, seasons: Sequence[int], fetcher: Fetcher) -> tuple[list[Any], int]:
    """Every game of the seasons, once each, and how many queries were neither cached nor
    fetched."""
    by_id: dict[int, dict[str, Any]] = {}
    missing = 0
    for season in seasons:
        for query in sport.queries(season):
            for game in _answered(query, fetcher):
                if game is None:
                    missing += 1
                else:
                    by_id[int(game.get("gameId", game.get("id", 0)))] = game
    return list(by_id.values()), missing


def _answered(query: Mapping[str, str], fetcher: Fetcher) -> Iterator[dict[str, Any] | None]:
    """The games of one query, splitting a basketball slice in two when it is full."""
    found = fetcher.get(query)
    if found is None:
        yield None
        return
    if len(found) < MOST_GAMES or "startDateRange" not in query:
        yield from found
        return
    start = datetime.fromisoformat(query["startDateRange"])
    end = datetime.fromisoformat(query["endDateRange"])
    middle = (start + (end - start) / 2).strftime("%Y-%m-%dT%H:%M:%SZ")
    for half in ({**query, "endDateRange": middle}, {**query, "startDateRange": middle}):
        yield from _answered(half, fetcher)


def _key(environ: Mapping[str, str], env_file: Path | None) -> str | None:
    if KEY in environ:
        return environ[KEY] or None
    if env_file is None:
        return None
    return read_env_file(env_file).get(KEY) or None


@dataclass(frozen=True)
class Game:
    season: int
    postseason: bool
    # From the favourite's side: the points it gives, its margin of victory, the points
    # scored and the total's line.
    spread: float
    margin: float
    points: float
    line: float
    # The fair chance of the favourite's moneyline, or None without one to trust.
    win: float | None


@dataclass
class Dropped:
    reasons: Counter[str] = field(default_factory=Counter)

    def __call__(self, reason: str) -> None:
        self.reasons[reason] += 1


def games(
    raw: Sequence[Mapping[str, Any]], provider: str, dropped: Dropped, teams: str | None = None
) -> list[Game]:
    """The games with a score and the provider's spread and total, from the favourite's
    side, with its moneyline's fair chance where both moneylines agree with the spread.
    Only those `teams` names, from `TEAMS`, where it is given."""
    found = []
    for row in raw:
        home, away = row.get("homeScore"), row.get("awayScore")
        if home is None or away is None or home == away == 0:
            dropped("no score, or 0-0 for a game not played")
            continue
        line = next((item for item in row["lines"] if item["provider"] == provider), None)
        if line is None:
            dropped("no line from the provider")
            continue
        spread, total = line.get("spread"), line.get("overUnder")
        if spread is None or total is None:
            dropped("no spread or no total")
            continue
        if spread == 0:
            dropped("a spread of 0")
            continue
        if home == away:
            dropped("a tie")
            continue
        if teams is not None and not _teams_kept(row, teams, dropped):
            continue
        # The spread is the home team's, so the home team is the favourite below 0.
        side = 1.0 if spread < 0 else -1.0
        found.append(
            Game(
                int(row["season"]),
                row["seasonType"] == "postseason",
                abs(float(spread)),
                (float(home) - float(away)) * side,
                float(home) + float(away),
                float(total),
                _win(line, home_favoured=spread < 0, dropped=dropped),
            )
        )
    return found


def _teams_kept(row: Mapping[str, Any], teams: str, dropped: Dropped) -> bool:
    """Whether the game is one of those `teams` names, counting it where it is not."""
    fbs = row.get("homeClassification") == FBS and row.get("awayClassification") == FBS
    if teams == "all" or fbs == (teams == FBS):
        return True
    dropped(
        "a team from outside FBS (read with --teams other)"
        if not fbs
        else "two FBS teams (read with --teams fbs)"
    )
    return False


def _win(line: Mapping[str, Any], *, home_favoured: bool, dropped: Dropped) -> float | None:
    home, away = line.get("homeMoneyline"), line.get("awayMoneyline")
    if home is None or away is None:
        dropped("no moneylines (kept for the side with the total)")
        return None
    try:
        prices = [decimal_from_american(float(home)), decimal_from_american(float(away))]
        chances = fair_probabilities(prices, "power")
    except ValueError:
        dropped("moneylines that are not prices (kept for the side with the total)")
        return None
    win = chances[0] if home_favoured else chances[1]
    if win <= EVEN:
        dropped(
            "moneylines that make the other team the favourite (kept for the side with the total)"
        )
        return None
    return win


def band(game: Game, edges: Sequence[float]) -> int:
    """Which band of the spread the game is in: the first whose top it does not pass."""
    return next(index for index, top in enumerate(edges) if game.spread <= top)


def band_name(index: int, edges: Sequence[float]) -> str:
    low = 0.0 if index == 0 else edges[index - 1]
    high = edges[index]
    if index == 0:
        return f"spread to {high:g}"
    return f"spread {low:g}-{high:g}" if math.isfinite(high) else f"spread over {low:g}"


def _bands(games: Sequence[Game], edges: Sequence[float]) -> Iterator[tuple[str, list[Game]]]:
    for index in range(len(edges)):
        yield band_name(index, edges), [game for game in games if band(game, edges) == index]


def _thirds(games: Sequence[Game]) -> Iterator[tuple[str, list[Game]]]:
    seasons = sorted({game.season for game in games})
    third = math.ceil(len(seasons) / 3)
    for start in range(0, len(seasons), third):
        chosen = seasons[start : start + third]
        part = [game for game in games if chosen[0] <= game.season <= chosen[-1]]
        yield f"{chosen[0]}-{chosen[-1]}", part


def _cover(game: Game) -> float:
    return game.margin - game.spread


def _won(game: Game) -> float:
    return game.margin


def _over(game: Game) -> float:
    return game.points - game.line


@dataclass(frozen=True)
class Phi:
    games: int
    phi: float
    error: float
    both: float
    apart: float


def phi(games: Sequence[Game], side: Callable[[Game], float]) -> Phi | None:
    """The correlation of `side` with the over, each counted as won or lost, leaving out a
    push on either."""
    kept = [(side(game) > 0, _over(game) > 0) for game in games if side(game) and _over(game)]
    count = len(kept)
    if count == 0:
        return None
    first = sum(won for won, _ in kept) / count
    second = sum(over for _, over in kept) / count
    both = sum(won and over for won, over in kept) / count
    spread = math.sqrt(first * (1 - first) * second * (1 - second))
    value = (both - first * second) / spread if spread else 0.0
    return Phi(count, value, 1 / math.sqrt(count), both, first * second)


def _phi_line(label: str, games: Sequence[Game]) -> str:
    parts = [f"  {label:<18}"]
    for name, side in (("cover", _cover), ("win", _won)):
        found = phi(games, side)
        if found is None:
            parts.append(f"{name}: no games")
            continue
        parts.append(
            f"{name}: {found.phi:+.4f} ± {found.error:.4f} over {found.games:>6,}, "
            f"both {found.both:.4f} vs {found.apart:.4f}"
        )
    return "  ".join(parts)


def margins(games: Sequence[Game]) -> float:
    """The correlation of the favourite's margin over the spread with the points over the
    total, before either is counted as won or lost."""
    count = len(games)
    first = sum(_cover(game) for game in games) / count
    second = sum(_over(game) for game in games) / count
    both = sum((_cover(game) - first) * (_over(game) - second) for game in games)
    one = sum((_cover(game) - first) ** 2 for game in games)
    other = sum((_over(game) - second) ** 2 for game in games)
    return both / math.sqrt(one * other)


def side_with_total(games: Sequence[Game], edges: Sequence[float]) -> None:
    print("The side with the total: the correlation of the favourite covering, or winning,")
    print("with the over, each counted as won or lost (phi), and how often both won against")
    print("how often they would if unlinked.")
    print(_phi_line("Every game", games))
    print(
        f"  {'':<18}the margins themselves: {margins(games):+.4f} ± {1 / math.sqrt(len(games)):.4f}"
    )
    for label, part in [*_bands(games, edges), *_thirds(games)]:
        print(_phi_line(label, part))
    print(_phi_line("Postseason", [game for game in games if game.postseason]))


# The four ways a favourite's spread and the total can land, each as the range on the
# scale of chances it wins on: the favourite covering is the top half of the margin's,
# and the over the top half of the points'.
PAIR_CELLS = {
    (True, True): ((EVEN, 1.0), (EVEN, 1.0)),
    (True, False): ((EVEN, 1.0), (0.0, EVEN)),
    (False, True): ((0.0, EVEN), (EVEN, 1.0)),
    (False, False): ((0.0, EVEN), (0.0, EVEN)),
}


def pair_counts(games: Sequence[Game]) -> Counter[tuple[bool, bool]]:
    """How many games landed each way on the spread and the total, leaving out pushes."""
    return Counter(
        (_cover(game) > 0, _over(game) > 0) for game in games if _cover(game) and _over(game)
    )


def pair_log_likelihood(counts: Mapping[tuple[bool, bool], int], value: float) -> float:
    return sum(
        count * math.log(max(rectangle(*PAIR_CELLS[cell], value), 1e-12))
        for cell, count in counts.items()
    )


def win_counts(games: Sequence[Game]) -> Counter[tuple[float, bool, bool]]:
    """How many games with the favourite's moneyline landed each way on who won and on the
    total, by the moneyline's chance to a thousandth, leaving out a push on the total."""
    return Counter(
        (round(game.win, 3), game.margin > 0, game.points > game.line)
        for game in games
        if game.win is not None and game.points != game.line
    )


def win_log_likelihood(counts: Mapping[tuple[float, bool, bool], int], value: float) -> float:
    """On the scale of chances, the favourite wins on the top `win` of the margin's, and the
    over on the top half of the points'."""
    return sum(
        count
        * math.log(
            max(
                rectangle(
                    (1.0 - win, 1.0) if won else (0.0, 1.0 - win),
                    (EVEN, 1.0) if over else (0.0, EVEN),
                    value,
                ),
                1e-12,
            )
        )
        for (win, won, over), count in counts.items()
    )


@dataclass(frozen=True)
class Fitted:
    """What a link is fitted on: the games counted by how they landed, and the
    log-likelihood of those counts at a link."""

    name: str
    counts: Callable[[Sequence[Game]], Counter[Any]]
    likelihood: Callable[[Mapping[Any, int], float], float]


COVER = Fitted("the favourite covering with the over", pair_counts, pair_log_likelihood)
WIN = Fitted("the favourite winning with the over", win_counts, win_log_likelihood)


def fit(likelihood: Callable[[float], float]) -> tuple[float, float]:
    """The link that makes the games likeliest, with its standard error."""
    low, high = -LIMIT, LIMIT
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(STEPS):
        a = high - ratio * (high - low)
        b = low + ratio * (high - low)
        if likelihood(a) > likelihood(b):
            high = b
        else:
            low = a
    best = (low + high) / 2.0
    step = 0.01
    curve = (likelihood(best + step) - 2.0 * likelihood(best) + likelihood(best - step)) / step**2
    return best, (1.0 / math.sqrt(-curve) if curve < 0 else math.inf)


@dataclass(frozen=True)
class BandLink:
    name: str
    # The link fitted before the split, with its error, and kept (or 0).
    fitted: float
    error: float
    before: float
    # How much it moved the log-likelihood of the seasons after the split, against 0.
    gain: float
    # Fitted again on every season, with its error, and what the tool should take.
    every: float
    every_error: float
    shipped: float
    games_before: int
    games_after: int


def band_link(name: str, part: Sequence[Game], split: int, on: Fitted = COVER) -> BandLink:
    """One band's link, fitted on `on` before the split and checked after it."""
    before = on.counts([game for game in part if game.season <= split])
    after = on.counts([game for game in part if game.season > split])
    if not before or not after:
        return BandLink(name, 0, math.inf, 0, 0, 0, math.inf, 0, 0, 0)
    value, error = fit(partial(on.likelihood, before))
    gain = on.likelihood(after, value) - on.likelihood(after, 0.0)
    held = abs(value) >= 2.0 * error and gain > 0.0
    every = before + after
    again, again_error = fit(partial(on.likelihood, every))
    return BandLink(
        name,
        value,
        error,
        value if held else 0.0,
        gain,
        again,
        again_error,
        round(again, 3) if held else 0.0,
        sum(before.values()),
        sum(after.values()),
    )


def links(
    games: Sequence[Game], edges: Sequence[float], split: int, on: Fitted = COVER
) -> list[BandLink]:
    """Each band's link, fitted on `on` before the split and checked after it."""
    return [band_link(name, part, split, on) for name, part in _bands(games, edges)]


def print_links(
    found: Sequence[BandLink], games: Sequence[Game], split: int, on: Fitted = COVER
) -> None:
    seasons = sorted({game.season for game in games})
    print(
        f"The link of the favourite's margin with the points, from {on.name}, fitted on "
        f"{seasons[0]}-{split} and checked on {split + 1}-{seasons[-1]}:"
    )
    for item in found:
        verdict = "holds" if item.before else "0"
        print(
            f"  {item.name:<18} {item.fitted:+.4f} ± {item.error:.4f} over "
            f"{item.games_before:>6,}; after: log-likelihood {item.gain:+.2f} over "
            f"{item.games_after:>6,}: {verdict}. Every season: {item.every:+.4f} ± "
            f"{item.every_error:.4f}"
        )
    shipped = ", ".join(f"{item.shipped:+.3f}" for item in found)
    print(f"  Figures for the tool, by band: {shipped}")


@dataclass(frozen=True)
class Pairing:
    label: str
    # Whether both won, the chance `sides_chance` gives from the favourite's moneyline and
    # an even spread, and the two chances multiplied.
    both: Callable[[Game], bool]
    margin: Callable[[float], float]
    multiplied: Callable[[float], float]


PAIRINGS = (
    Pairing(
        "Favourite's moneyline + its spread",
        lambda game: game.margin > game.spread,
        lambda win: min(win, EVEN),
        lambda win: win * EVEN,
    ),
    Pairing(
        "Underdog's moneyline + its spread",
        lambda game: game.margin < 0,
        lambda win: min(1 - win, EVEN),
        lambda win: (1 - win) * EVEN,
    ),
    Pairing(
        "Favourite's moneyline + underdog's spread",
        lambda game: 0 < game.margin < game.spread,
        lambda win: max(win + EVEN - 1, 0.0),
        lambda win: win * EVEN,
    ),
    Pairing(
        "Underdog's moneyline + favourite's spread",
        lambda game: game.spread < game.margin < 0,
        lambda _win: 0.0,
        lambda win: (1 - win) * EVEN,
    ),
)


# The favourite's moneyline with the underdog's spread, which wins when the favourite wins
# by less than the points.
NARROW = PAIRINGS[2]


def _priced(games: Sequence[Game]) -> list[tuple[Game, float]]:
    """The games with a half-point spread and the favourite's moneyline."""
    return [
        (game, game.win) for game in games if game.win is not None and not game.spread.is_integer()
    ]


@dataclass(frozen=True)
class Check:
    # How often both legs won, with its standard error, against the chance `sides_chance`
    # works out and the two chances multiplied.
    both: float
    error: float
    margin: float
    multiplied: float

    @property
    def gap(self) -> float:
        """How many standard errors what happened is from `sides_chance`."""
        return (self.both - self.margin) / self.error if self.error else 0.0


def check_pairing(pairing: Pairing, priced: Sequence[tuple[Game, float]]) -> Check:
    count = len(priced)
    both = sum(pairing.both(game) for game, _ in priced) / count
    return Check(
        both,
        math.sqrt(both * (1 - both) / count),
        sum(pairing.margin(win) for _, win in priced) / count,
        sum(pairing.multiplied(win) for _, win in priced) / count,
    )


def _sides_lines(label: str, games: Sequence[Game]) -> list[str]:
    priced = _priced(games)
    if not priced:
        return [f"  {label}: no games"]
    lines = [f"  {label}, {len(priced):,} games:"]
    for pairing in PAIRINGS:
        found = check_pairing(pairing, priced)
        lines.append(
            f"    {pairing.label:<42} both won {found.both:.4f} ± {found.error:.4f}, from the "
            f"margin {found.margin:.4f} ({found.gap:+.1f} errors), multiplied "
            f"{found.multiplied:.4f}"
        )
    return lines


@dataclass(frozen=True)
class Share:
    """How often a narrow win came in, against the chance `sides_chance` gives it."""

    games: int
    won: int
    expected: float
    # The standard error of `share`, from how far the games would vary at that chance.
    error: float

    @property
    def share(self) -> float:
        return self.won / self.expected


def narrow_share(priced: Sequence[tuple[Game, float]], total: bool | None = None) -> Share | None:
    """How often the favourite won by less than the points, as a share of its chance, or
    with the over (`total` True) or the under. None where no game gives it a chance."""
    part = 1.0 if total is None else EVEN
    if total is not None:
        priced = [(game, win) for game, win in priced if _over(game)]
    chances = [NARROW.margin(win) * part for _, win in priced]
    expected = sum(chances)
    if not expected:
        return None
    won = sum(
        NARROW.both(game) and (total is None or (_over(game) > 0) == total) for game, _ in priced
    )
    spread = math.sqrt(sum(chance * (1.0 - chance) for chance in chances))
    return Share(len(priced), won, expected, spread / expected)


def print_narrow_shares(games: Sequence[Game], tops: Sequence[float], split: int) -> None:
    print("  The favourite winning by less than the points, as a share of its chance:")
    for index in range(len(tops)):
        priced = [(game, win) for game, win in _priced(games) if band(game, tops) == index]
        parts = (
            (f"to {split}", [each for each in priced if each[0].season <= split], None),
            ("after it", [each for each in priced if each[0].season > split], None),
            ("every season", priced, None),
            ("with the over", priced, True),
            ("with the under", priced, False),
        )
        name = band_name(index, tops) if len(tops) > 1 else "every spread"
        for label, part, total in parts:
            found = narrow_share(part, total)
            said = (
                "no games"
                if found is None
                else f"{found.won:>5,} of {found.games:>6,} games, expected {found.expected:8.1f}: "
                f"{found.share:.3f} ± {found.error:.3f}"
            )
            print(f"    {name}, {label}: {said}")


def moneyline_with_spread(
    games: Sequence[Game], edges: Sequence[float], tops: Sequence[float], split: int
) -> None:
    print("The moneyline with the spread, on half-point spreads with both moneylines:")
    lines = _sides_lines("Every game", games)
    for label, part in [*_bands(games, edges), *_thirds(games)]:
        lines += _sides_lines(label, part)
    print("\n".join(lines))
    print_narrow_shares(games, tops, split)


@dataclass(frozen=True)
class Three:
    season: int
    band: int
    win: float
    # Which region of the margin, and which side of the total, the game landed in.
    region: int
    total: int


REGIONS = ("underdog wins", "favourite wins, no cover", "favourite covers")
REGION_LEGS = (
    "underdog moneyline + underdog points",
    "favourite moneyline + underdog points",
    "favourite moneyline + favourite spread",
)
TOTALS = ("under", "over")


def _three(games: Sequence[Game], edges: Sequence[float]) -> list[Three]:
    """The games three legs can be measured on: a half-point spread, the favourite's
    moneyline and no push on the total."""
    found = []
    for game, win in _priced(games):
        if game.points == game.line:
            continue
        region = 0 if game.margin < 0 else 1 if game.margin < game.spread else 2
        found.append(
            Three(game.season, band(game, edges), win, region, int(game.points > game.line))
        )
    return found


def cell(game: Three, region: int, total: int, value: float) -> float:
    """The chance of a region of the margin with a side of the total, linked by `value`.

    The scale of chances runs from the underdog's side of the margin to the favourite's,
    and from the under to the over, so a positive link is the favourite with the over.
    """
    edges = (0.0, 1.0 - game.win, max(1.0 - game.win, 1.0 - EVEN), 1.0)
    points = (0.0, 1.0 - EVEN, 1.0)
    return rectangle((edges[region], edges[region + 1]), (points[total], points[total + 1]), value)


def three_log_likelihood(games: Sequence[Three], values: Sequence[float]) -> float:
    return sum(
        math.log(max(cell(game, game.region, game.total, values[game.band]), 1e-12))
        for game in games
    )


def cells(games: Sequence[Three], values: Sequence[float]) -> None:
    for region, legs in enumerate(REGION_LEGS):
        for total, side in enumerate(TOTALS):
            chances = [cell(game, region, total, values[game.band]) for game in games]
            expected = sum(chances)
            spread = math.sqrt(sum(chance * (1 - chance) for chance in chances))
            won = sum(game.region == region and game.total == total for game in games)
            print(
                f"    {legs} + {side:<5}  won {won:>5}, expected {expected:8.1f} "
                f"({(won - expected) / spread:+.2f} standard errors)"
            )


def three_legs(
    games: Sequence[Game], edges: Sequence[float], split: int, found: Sequence[BandLink]
) -> None:
    every = _three(games, edges)
    if not every:
        print("Three legs: no games with a half-point spread and both moneylines.")
        return
    seasons = sorted({game.season for game in every})
    print(f"Three legs: {len(every):,} games from {seasons[0]} to {seasons[-1]}.")
    print("  Where each game's margin landed against what the moneyline and spread expected:")
    unlinked = [0.0] * len(edges)
    for region, name in enumerate(REGIONS):
        expected = sum(cell(game, region, 0, 0.0) + cell(game, region, 1, 0.0) for game in every)
        won = sum(game.region == region for game in every)
        print(f"    {name:<25} {won:>6,} games, expected {expected:9.1f}")
    held = [game for game in every if game.season > split]
    if not held:
        print(f"  No such games after {split}: nothing to check.")
        return
    before = [item.before for item in found]
    gain = three_log_likelihood(held, before) - three_log_likelihood(held, unlinked)
    print(
        f"  On {split + 1}-{seasons[-1]} ({len(held):,} games), the links fitted before and kept "
        f"change the log-likelihood by {gain:+.2f} against 0. Those seasons chose which bands "
        "keep a link, so this is no check apart from the link's own."
    )
    print("  The six parlays of those games, unlinked:")
    cells(held, unlinked)
    print(
        "  And at the links fitted before " + ", ".join(f"{value:+.3f}" for value in before) + ":"
    )
    cells(held, before)


def upsets(games: Sequence[Game], edges: Sequence[float], found: Sequence[BandLink]) -> None:
    """In each band with a link, whether each team winning goes with the total as the link
    says. A link fitted on the favourite covering says nothing of a win on its own, and one
    fitted on the favourite winning is checked where the underdog wins too. Every game with
    the favourite's moneyline and no push on the total counts, whatever its spread."""
    for index, item in enumerate(found):
        if not item.shipped:
            continue
        part = [
            (game, game.win)
            for game in games
            if game.win is not None and game.points != game.line and band(game, edges) == index
        ]
        print(f"  Every season, {band_name(index, edges)}, {len(part):,} games with moneylines:")
        print(
            f"  who won, with the total, against unlinked and at the link of {item.shipped:+.3f}:"
        )
        for winner, underdog in (("underdog", True), ("favourite", False)):
            for total, side in enumerate(TOTALS):
                won = sum(
                    (game.margin < 0) == underdog and (game.points > game.line) == bool(total)
                    for game, _ in part
                )
                apart, linked = (
                    sum(
                        rectangle(
                            (0.0, 1.0 - win) if underdog else (1.0 - win, 1.0),
                            (0.0, EVEN) if total == 0 else (EVEN, 1.0),
                            value,
                        )
                        for _, win in part
                    )
                    for value in (0.0, item.shipped)
                )
                print(
                    f"    {winner:<9} wins, {side:<5}  {won:>5}, unlinked {apart:7.1f}, "
                    f"linked {linked:7.1f}"
                )


# How the report names the games each of `TEAMS` reads.
TEAMS_READ = {
    FBS: ", games between two FBS teams",
    "other": ", games with a team from outside FBS",
    "all": "",
}


def report(
    sport: Sport,
    raw: Sequence[Mapping[str, Any]],
    provider: str,
    split: int,
    teams: str | None = None,
) -> None:
    dropped = Dropped()
    found = games(raw, provider, dropped, teams)
    if not found:
        print(f"No games with {provider}'s spread and total.")
        return
    seasons = sorted({game.season for game in found})
    post = sum(game.postseason for game in found)
    which = "" if teams is None else TEAMS_READ[teams]
    print(
        f"{sport.name.capitalize()}, {provider}'s lines, of unknown timing{which}: "
        f"{len(found):,} games from {seasons[0]} to {seasons[-1]}, {post:,} of them in the "
        "postseason."
    )
    for reason, count in dropped.reasons.most_common():
        print(f"  Left out, {reason}: {count:,}")
    print()
    side_with_total(found, sport.edges)
    print()
    fitted = links(found, sport.edges, split)
    print_links(fitted, found, split)
    print()
    wins = links(found, sport.edges, split, WIN)
    print_links(wins, found, split, WIN)
    print(
        "  Where this link holds, the tool counts it for a team winning (Band.winning). Where "
        "only the spread's does, a moneyline goes with the total only beside its own spread "
        "(Band.moneyline)."
    )
    print()
    moneyline_with_spread(found, sport.edges, sport.narrow, split)
    print()
    three_legs(found, sport.edges, split, fitted)
    for held in (fitted, wins):
        upsets(found, sport.edges, held)


def providers(raw: Sequence[Mapping[str, Any]]) -> None:
    """How many scored games each provider has a spread, total and moneylines for, by
    season."""
    counts: Counter[tuple[int, str, str]] = Counter()
    for row in raw:
        if row.get("homeScore") is None:
            continue
        for line in row["lines"]:
            has = line.get("spread") is not None and line.get("overUnder") is not None
            both = has and line.get("homeMoneyline") is not None
            what = "all three" if both else "spread and total" if has else "less"
            counts[(int(row["season"]), line["provider"], what)] += 1
    for (season, provider, what), count in sorted(counts.items()):
        print(f"  {season} {provider:<26} {what:<17} {count:>5}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sport", choices=sorted(SPORTS), required=True)
    parser.add_argument("--first", type=int)
    parser.add_argument("--last", type=int)
    parser.add_argument("--split", type=int)
    parser.add_argument("--provider")
    parser.add_argument(
        "--teams", choices=TEAMS, help="college football's games, by the teams' division"
    )
    parser.add_argument("--fetch", action="store_true", help="fetch what is not cached")
    parser.add_argument("--env-file", type=Path, help=f"a .env file with {KEY}")
    parser.add_argument("--most-calls", type=int, default=MOST_CALLS)
    parser.add_argument("--keep", type=int, default=KEEP)
    parser.add_argument("--providers", action="store_true", help="count games by provider")
    args = parser.parse_args()
    sport = SPORTS[args.sport]
    first = args.first or sport.first
    last = args.last or sport.last
    if args.teams is not None and sport.teams is None:
        sys.exit(f"{sport.name.capitalize()} gives no division to read games by.")
    today = datetime.now(UTC).date()
    if sport.ends(last) > today:
        sys.exit(
            f"The {last} season is not over until {sport.ends(last).isoformat()}: its answers "
            "would be kept as if complete."
        )
    folder = load_settings(env_file=args.env_file).cache_dir / sport.folder
    key = _key(os.environ, args.env_file) if args.fetch else None
    if args.fetch and key is None:
        sys.exit(f"--fetch needs {KEY} in the environment or in --env-file.")
    fetcher = Fetcher(sport, folder, key, args.most_calls, args.keep)
    try:
        raw, missing = raw_games(sport, range(first, last + 1), fetcher)
    except OutOfCallsError as stopped:
        sys.exit(f"Fetching {stopped}, after {fetcher.calls} calls. What came is kept.")
    finally:
        fetcher.close()
    if args.fetch:
        left = "" if fetcher.remaining is None else f", {fetcher.remaining} left this month"
        print(f"Calls made: {fetcher.calls}{left}.")
    if missing:
        sys.exit(f"{missing} queries are not cached: run with --fetch to fetch them.")
    if args.providers:
        providers(raw)
        return
    report(
        sport,
        raw,
        args.provider or sport.provider,
        args.split or sport.split,
        args.teams or sport.teams,
    )


if __name__ == "__main__":
    main()
