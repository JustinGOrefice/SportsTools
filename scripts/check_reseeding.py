# ruff: noqa: T201 - a script whose output is what it prints
"""Check how Sleeper pairs the teams in a playoff bracket that re-seeds (issue #66).

Sleeper sends `playoff_seed_type` with a league's settings and does not document it. A
league sending 1 re-seeds its bracket after each round. Before the title chance follows
re-seeding, this script reads public leagues through Sleeper's documented, read-only API
(https://docs.sleeper.com/) and checks, round by round, whether Sleeper pairs the best seed
left with the worst seed left, or keeps the bracket as drawn.

It starts from your leagues and reads the other leagues of the people in them. It leaves
your own leagues out of the check, and it prints no team, user or league names or ids:
each league is "League 1", "League 2" and so on, and each team is its seed. It writes no
files.

    uv run python scripts/check_reseeding.py                 # SLEEPER_USERNAME from .env
    uv run python scripts/check_reseeding.py --username NAME
    uv run python scripts/check_reseeding.py --hops 2        # look one step further out

A league's seeds are worked out from its regular season: wins, then ties, then points
scored. A league whose first round does not pair the teams as those seeds would (divisions,
or another tiebreak) is listed as "seeds unclear" and left out of the counts.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BASE_URL = "https://api.sleeper.app/v1"
RESEEDED = 1
SIZES = (6, 8)
SEASONS = ("2022", "2023", "2024", "2025", "2026")
# Sleeper asks callers to stay under 1000 calls a minute; this stays far below it.
PAUSE = 0.12

Json = Any


class Reader:
    """Reads Sleeper's API, counting calls and stopping at a limit."""

    def __init__(self, limit: int) -> None:
        self.calls = 0
        self.limit = limit

    def get(self, path: str) -> Json:
        if self.calls >= self.limit:
            raise LimitReachedError
        self.calls += 1
        time.sleep(PAUSE)
        request = urllib.request.Request(  # noqa: S310 - a fixed https address
            f"{BASE_URL}{path}", headers={"User-Agent": "sportstools-check"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:  # noqa: PLR2004 - not found
                return None
            raise


class LimitReachedError(Exception):
    """The most calls this run may make have been made."""


def username_from_env() -> str | None:
    found = os.environ.get("SLEEPER_USERNAME")
    env = Path(".env")
    if found or not env.is_file():
        return found
    for line in env.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "SLEEPER_USERNAME" and value.strip():
            return value.strip().strip("\"'")
    return None


def standard_order(size: int) -> list[int]:
    """The seeds of a full bracket in the order they are drawn: 1, 8, 4, 5, 3, 6, 2, 7."""
    order = [1]
    while len(order) < size:
        total = 2 * len(order) + 1
        order = [seed for top in order for seed in (top, total - top)]
    return order


def bracket_size(teams: int) -> int:
    size = 1
    while size < teams:
        size *= 2
    return size


def outside_in(seeds: Iterable[int]) -> set[tuple[int, int]]:
    """Pairs the best seed left with the worst, the second best with the second worst."""
    ordered = sorted(seeds)
    return {(ordered[index], ordered[-1 - index]) for index in range(len(ordered) // 2)}


def drawn(seeds: Iterable[int], round_number: int, teams: int) -> set[tuple[int, int]]:
    """The pairs a bracket kept as drawn gives in a round, from the seeds left in it."""
    left = set(seeds)
    order = standard_order(bracket_size(teams))
    block = 2**round_number
    pairs: set[tuple[int, int]] = set()
    for start in range(0, len(order), block):
        found = sorted(seed for seed in order[start : start + block] if seed in left)
        if len(found) == 2:  # noqa: PLR2004 - a pair
            pairs.add((found[0], found[1]))
    return pairs


def pair(one: int, other: int) -> tuple[int, int]:
    return (one, other) if one <= other else (other, one)


def show(pairs: Iterable[tuple[int, int]]) -> str:
    return ", ".join(f"{one} v {other}" for one, other in sorted(pairs)) or "-"


def source(match: Mapping[str, Json], side: str) -> str:
    """Where a side of a match is filled from, without its team."""
    found = match.get(f"{side}_from")
    if found is None and isinstance(match.get(side), dict):
        found = match[side]
    if not isinstance(found, dict):
        return "set" if match.get(side) is not None else "empty"
    kind, number = next(iter(found.items()))
    return f"{'winner' if kind == 'w' else 'loser'} of match {number}"


@dataclass
class Tally:
    leagues: int = 0
    unclear: int = 0
    rounds: int = 0
    telling: int = 0
    outside: int = 0
    as_drawn: int = 0
    neither: int = 0
    consolation_telling: int = 0
    consolation_outside: int = 0
    consolation_drawn: int = 0
    sources: list[str] = field(default_factory=list)


def seeds_from_standings(rosters: Sequence[Json], teams: int) -> dict[int, int]:
    def key(roster: Json) -> tuple[float, float, int]:
        settings = roster.get("settings") or {}
        wins = (settings.get("wins") or 0) + (settings.get("ties") or 0) / 2
        points = (settings.get("fpts") or 0) + (settings.get("fpts_decimal") or 0) / 100
        return (-wins, -points, roster["roster_id"])

    ordered = sorted(rosters, key=key)[:teams]
    return {roster["roster_id"]: index + 1 for index, roster in enumerate(ordered)}


def first_round_fits(bracket: Sequence[Json], seed: Mapping[int, int], teams: int) -> bool:
    """Whether round 1 pairs the teams as the seeds from the standings would."""
    pairs = set()
    for match in bracket:
        if match.get("r") != 1:
            continue
        one, other = match.get("t1"), match.get("t2")
        if not isinstance(one, int) or not isinstance(other, int):
            return False
        if one not in seed or other not in seed:
            return False
        pairs.add(pair(seed[one], seed[other]))
    return pairs == drawn(range(1, teams + 1), 1, teams)


def check_league(label: str, league: Json, reader: Reader, tally: Tally) -> None:
    settings = league.get("settings") or {}
    teams = settings["playoff_teams"]
    bracket = reader.get(f"/league/{league['league_id']}/winners_bracket") or []
    if not any(match.get("w") for match in bracket):
        return
    rosters = reader.get(f"/league/{league['league_id']}/rosters") or []
    seed = seeds_from_standings(rosters, teams)
    head = f"{label}: {league.get('season')}, {teams} playoff teams"
    tally.leagues += 1
    if not first_round_fits(bracket, seed, teams):
        tally.unclear += 1
        print(f"{head}, seeds unclear (left out)")
        return
    print(head)
    alive = set(seed)
    losers: set[int] = set()
    rounds = max(match.get("r", 0) for match in bracket)
    for number in range(1, rounds + 1):
        matches = [match for match in bracket if match.get("r") == number]
        winners_side = [
            match
            for match in matches
            if isinstance(match.get("t1"), int)
            and isinstance(match.get("t2"), int)
            and match["t1"] in alive
            and match["t2"] in alive
        ]
        consolation = [
            match
            for match in matches
            if isinstance(match.get("t1"), int)
            and isinstance(match.get("t2"), int)
            and match["t1"] in losers
            and match["t2"] in losers
        ]
        if number > 1 and winners_side:
            tally.rounds += 1
            left = {seed[team] for match in winners_side for team in (match["t1"], match["t2"])}
            paired = {pair(seed[match["t1"]], seed[match["t2"]]) for match in winners_side}
            best_worst = outside_in(left)
            as_drawn = drawn(left, number, teams)
            tells = best_worst != as_drawn
            fits = [
                name
                for name, pairs in (("best v worst", best_worst), ("as drawn", as_drawn))
                if paired == pairs
            ]
            verdict = " and ".join(fits) or "neither"
            tally.neither += not fits
            if tells:
                tally.telling += 1
                tally.outside += paired == best_worst
                tally.as_drawn += paired == as_drawn
            sides = "; ".join(
                f"match {match.get('m')}: {source(match, 't1')} / {source(match, 't2')}"
                for match in winners_side
            )
            tally.sources.append(sides)
            print(
                f"  round {number}: seeds left {sorted(left)}; Sleeper paired {show(paired)}"
                f" | best v worst {show(best_worst)} | as drawn {show(as_drawn)}"
                f" | {verdict}{'' if tells else ' (the two agree here)'}"
            )
            print(f"    filled from: {sides}")
        if consolation:
            pool = {seed[team] for team in losers}
            paired = {pair(seed[match["t1"]], seed[match["t2"]]) for match in consolation}
            best_worst = outside_in(pool)
            by_sources = drawn_losers(bracket, seed, number)
            if by_sources and best_worst != by_sources:
                tally.consolation_telling += 1
                tally.consolation_outside += paired == best_worst
                tally.consolation_drawn += paired == by_sources
            print(
                f"  round {number}, games among the last round's losers: seeds {sorted(pool)};"
                f" Sleeper paired {show(paired)} | best v worst {show(best_worst)}"
                f" | as the bracket's sources give {show(by_sources)}"
            )
        # The losers of this round's winners' side are out of the running for the title.
        losers = {match["l"] for match in winners_side if isinstance(match.get("l"), int)}
        alive -= losers


def drawn_losers(
    bracket: Sequence[Json], seed: Mapping[int, int], number: int
) -> set[tuple[int, int]]:
    """The pairs of losers the bracket's own sources give in a round."""
    by_number = {match.get("m"): match for match in bracket}
    pairs: set[tuple[int, int]] = set()
    for match in bracket:
        if match.get("r") != number:
            continue
        found = []
        for side in ("t1", "t2"):
            origin = match.get(f"{side}_from")
            if isinstance(origin, dict) and "l" in origin:
                loser = (by_number.get(origin["l"]) or {}).get("l")
                if isinstance(loser, int) and loser in seed:
                    found.append(seed[loser])
        if len(found) == 2:  # noqa: PLR2004 - a pair
            one, other = sorted(found)
            pairs.add((one, other))
    return pairs


def candidates(reader: Reader, user_id: str, hops: int) -> list[Json]:
    """The leagues of the people in your leagues, out to `hops` steps, without your own."""
    own: set[str] = set()
    leagues: dict[str, Json] = {}
    users: set[str] = {user_id}
    seen: set[str] = set()
    for hop in range(hops + 1):
        members: set[str] = set()
        for user in sorted(users - seen):
            seen.add(user)
            for season in SEASONS:
                for league in reader.get(f"/user/{user}/leagues/nfl/{season}") or []:
                    league_id = league["league_id"]
                    if hop == 0:
                        own.add(league_id)
                    if league_id in leagues:
                        continue
                    leagues[league_id] = league
                    if hop < hops:
                        members |= {
                            member["user_id"]
                            for member in reader.get(f"/league/{league_id}/users") or []
                        }
        users = members
    return [
        league
        for league_id, league in leagues.items()
        if league_id not in own and (league.get("settings") or {}).get("playoff_teams") in SIZES
    ]


def summary(name: str, tally: Tally) -> None:
    print(f"\n{name}: {tally.leagues} leagues with a bracket played, {tally.unclear} left out")
    print(
        f"  later rounds read: {tally.rounds}; rounds where best v worst and the drawn"
        f" bracket differ: {tally.telling}"
    )
    print(
        f"  in those, Sleeper paired best v worst {tally.outside} times and as drawn"
        f" {tally.as_drawn} times; rounds that fit neither (any round): {tally.neither}"
    )
    print(
        f"  games among losers where the rules differ: {tally.consolation_telling};"
        f" best v worst {tally.consolation_outside}, as the bracket's sources give"
        f" {tally.consolation_drawn}"
    )
    kinds = sorted(set(tally.sources))
    if kinds:
        print(f"  how later rounds name their teams' sources (first few): {kinds[:3]}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--username", default=None)
    parser.add_argument("--hops", type=int, default=1, help="how far out from your leagues")
    parser.add_argument("--max-calls", type=int, default=900)
    parser.add_argument("--max-leagues", type=int, default=40, help="per kind of bracket")
    args = parser.parse_args(argv)
    username = args.username or username_from_env()
    if not username:
        print("error: give --username or set SLEEPER_USERNAME in .env", file=sys.stderr)
        return 2
    reader = Reader(args.max_calls)
    user = reader.get(f"/user/{username}")
    if not user:
        print("error: Sleeper has no such user", file=sys.stderr)
        return 2
    reseeded, kept = Tally(), Tally()
    try:
        found = candidates(reader, user["user_id"], args.hops)
        print(f"Leagues of 6 or 8 playoff teams found, yours left out: {len(found)}\n")
        counts = {True: 0, False: 0}
        for league in found:
            reseeds = (league.get("settings") or {}).get("playoff_seed_type") == RESEEDED
            if counts[reseeds] >= args.max_leagues:
                continue
            counts[reseeds] += 1
            label = f"{'Re-seeding' if reseeds else 'Drawn'} league {counts[reseeds]}"
            check_league(label, league, reader, reseeded if reseeds else kept)
    except LimitReachedError:
        print(f"\n(stopped at {args.max_calls} calls; --max-calls raises it)")
    summary("Leagues that re-seed (playoff_seed_type 1)", reseeded)
    summary("Leagues kept as drawn (any other value)", kept)
    print(f"\nCalls made: {reader.calls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
