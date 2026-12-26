"""Made-up leagues for a past week, and the start/sit calls the lineup engine makes in them.

The owner's real rosters from past weeks are not available, and would be real league data
if they were. So each replayed week is dealt into made-up teams: the best-projected players
at each position, as many as a league of that shape would roster, shared out at random.
The lineup engine then picks each team's starters exactly as `sportstools start-sit` does,
and each call's confidence is graded against what the two players went on to score.

The teams of a made-up league then play each other in pairs, each with the lineup the
engine set, and the chance to win that `sportstools matchups` gives the favourite is graded
against which lineup scored more.

The same players, before they are dealt, give every pair in one game who could meet in a
call. Those pairs test the link the confidence puts between two players in the same game.
Every pair in one game, by position, tests the links the chance to win leaves at 0, such
as a quarterback's with his own receivers.
"""

import math
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations

from sportstools.backtest.models import (
    GradedCall,
    GradedMatchup,
    GradedPair,
    GradedPlayer,
    WeekReplay,
)
from sportstools.lineup.advice import Advice, advise
from sportstools.lineup.confidence import EVEN, SAME_GAME_LINK, combined_spread, same_game_link
from sportstools.lineup.matchup import Basis, Entry, Side, gap, win_chance
from sportstools.projections.models import (
    DEFENDER_POSITIONS,
    PLAYER_POSITIONS,
    POSITIONS,
    TEAM_DEFENCE,
)
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sportstools.sleeper.models import RosterSlots

# The lineup shape when no league is named.
DEFAULT_SLOTS = RosterSlots(("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K"), bench=6)
DEFAULT_TEAMS = 12
# How many made-up leagues each week is dealt into.
DEFAULT_LEAGUES = 5
DEFAULT_SEED = 1

# The positions bench spots go to, in turn, among the positions the league starts.
BENCH_ORDER = ("RB", "WR", "RB", "WR", "QB", "TE")

# Each player's outlook, by player id.
Outlooks = Mapping[str, PlayerOutlook]

# No replayed player has a kickoff time, so nobody is locked whatever the time is.
_NOW = datetime(2000, 1, 1, tzinfo=UTC)


def playable_slots(slots: RosterSlots) -> tuple[str, ...]:
    """The starting slots a projected position can fill, which leaves out any slot for a
    position the projections do not cover."""
    return tuple(
        slot for slot in slots.starting if RosterSlots.eligible_positions(slot) & set(POSITIONS)
    )


def graded_positions(slots: RosterSlots) -> frozenset[str]:
    """The positions a backtest grades for a lineup: every player's on offence and every
    kicker's, and team defences' and each defender's position when the lineup starts one. A
    league that starts none has no use for their projections."""
    started = {
        position for slot in slots.starting for position in RosterSlots.eligible_positions(slot)
    }
    return frozenset(PLAYER_POSITIONS) | (started & {TEAM_DEFENCE, *DEFENDER_POSITIONS})


def _flex_position(eligible: frozenset[str], counts: dict[str, int]) -> str:
    """The position a made-up team rosters one more of for a slot that takes several."""
    if "QB" in eligible:
        return "QB"
    # Linebackers first among defenders, as they score the most.
    for shared in (("RB", "WR"), ("LB", "DL", "DB")):
        found = [position for position in shared if position in eligible]
        if found:
            return min(found, key=lambda position: counts[position])
    return next(position for position in POSITIONS if position in eligible)


def roster_counts(slots: RosterSlots) -> dict[str, int]:
    """How many players of each position a made-up team holds in a league of this shape.

    One for each slot of that position, one for each flex slot (a quarterback for a
    superflex, otherwise a running back or a receiver, or a defender for a defenders' flex,
    whichever the team holds fewest of so far), and the bench spots shared out in
    `BENCH_ORDER`.
    """
    counts = dict.fromkeys(POSITIONS, 0)
    flexes = []
    for slot in playable_slots(slots):
        if slot in counts:
            counts[slot] += 1
        else:
            flexes.append(RosterSlots.eligible_positions(slot))
    for eligible in flexes:
        counts[_flex_position(eligible, counts)] += 1
    benched = [position for position in BENCH_ORDER if counts[position]]
    for spot in range(slots.bench if benched else 0):
        counts[benched[spot % len(benched)]] += 1
    return {position: count for position, count in counts.items() if count}


def rostered(
    players: Iterable[GradedPlayer], slots: RosterSlots, teams: int
) -> dict[str, list[GradedPlayer]]:
    """The players a made-up league holds, by position: the best-projected at each."""
    everyone = list(players)
    pools = {}
    for position, count in roster_counts(slots).items():
        ranked = sorted(
            (player for player in everyone if player.position == position),
            key=lambda player: (-player.projected, player.player_id),
        )
        pools[position] = ranked[: teams * count]
    return pools


def deal(
    players: Iterable[GradedPlayer], slots: RosterSlots, teams: int, rng: random.Random
) -> list[list[GradedPlayer]]:
    """Share the best-projected players at each position out at random between the teams."""
    rosters: list[list[GradedPlayer]] = [[] for _ in range(teams)]
    for pool in rostered(players, slots, teams).values():
        rng.shuffle(pool)
        for index, player in enumerate(pool):
            rosters[index % teams].append(player)
    return rosters


def _outcome(starter: float, alternative: float) -> float:
    if starter == alternative:
        return 0.5
    return float(starter > alternative)


def _advised(roster: Sequence[GradedPlayer], slots: RosterSlots) -> tuple[Advice, Outlooks]:
    """The start/sit engine's calls for one made-up team, with each player's outlook."""
    lineup = TeamLineup(
        team_name="",
        wins=0,
        losses=0,
        ties=0,
        # Every slot starts empty, so the engine chooses the whole lineup.
        starters=tuple(LineupSlot(slot, None) for slot in playable_slots(slots)),
        bench=tuple(
            LineupPlayer(player.player_id, player.player_id, player.position, player.team)
            for player in roster
        ),
        reserve=(),
        taxi=(),
    )
    outlooks = {
        player.player_id: PlayerOutlook(
            player.player_id,
            player.player_id,
            player.position,
            player.team,
            points=player.projected,
            spread=player.spread,
            opponent=player.opponent,
            games=player.games,
        )
        for player in roster
    }
    return advise(lineup, outlooks, _NOW), outlooks


def _calls(roster: Sequence[GradedPlayer], advice: Advice) -> list[GradedCall]:
    """The calls in `advice` that have a confidence, each with its result."""
    by_id = {player.player_id: player for player in roster}
    calls = []
    for call in advice.calls:
        if call.player is None or call.alternative is None or call.confidence is None:
            continue
        starter, other = by_id[call.player.player_id], by_id[call.alternative.player_id]
        same_game = starter.same_game(other)
        calls.append(
            GradedCall(
                season=starter.season,
                week=starter.week,
                slot=call.slot,
                position=starter.position,
                confidence=call.confidence,
                gap=starter.projected - other.projected,
                spread=combined_spread(
                    starter.spread,
                    other.spread,
                    same_game_link(
                        (starter.position, starter.team),
                        (other.position, other.team),
                        SAME_GAME_LINK,
                    )
                    if same_game
                    else 0.0,
                ),
                outcome=_outcome(starter.actual, other.actual),
                same_game=same_game,
                starter_miss=starter.miss,
                other_miss=other.miss,
            )
        )
    return calls


def team_calls(roster: Sequence[GradedPlayer], slots: RosterSlots) -> list[GradedCall]:
    """The calls the lineup engine makes for one made-up team, each with its result.

    Only a call with a confidence is graded: a starter with nobody to come in for him has
    none.
    """
    advice, _ = _advised(roster, slots)
    return _calls(roster, advice)


@dataclass(frozen=True)
class _Team:
    """A made-up team's starters as the start/sit engine sets them, and what they scored."""

    side: Side
    scored: float


def _team(roster: Sequence[GradedPlayer], advice: Advice, outlooks: Outlooks) -> _Team:
    by_id = {player.player_id: player for player in roster}
    entries = []
    scored = 0.0
    for call in advice.calls:
        if call.player is None:
            # A slot the roster cannot fill counts for nothing, as `matchups` counts it.
            entries.append(Entry(call.slot, None, Basis.EMPTY, 0.0))
            continue
        player = by_id[call.player.player_id]
        entries.append(
            Entry(
                call.slot,
                outlooks[player.player_id],
                Basis.PROJECTED,
                player.projected,
                player.spread,
            )
        )
        scored += player.actual
    return _Team(Side("", tuple(entries)), scored)


def _matchup(week: WeekReplay, first: _Team, second: _Team) -> GradedMatchup:
    """The game between two made-up teams, told from the side of the one favoured."""
    chance = win_chance(first.side, second.side)
    if chance < EVEN:
        first, second, chance = second, first, 1.0 - chance
    expected, variance = gap(first.side, second.side)
    return GradedMatchup(
        season=week.season,
        week=week.week,
        confidence=chance,
        gap=expected,
        spread=math.sqrt(variance),
        outcome=_outcome(first.scored, second.scored),
    )


@dataclass(frozen=True)
class GradedLeagues:
    """Everything graded in the made-up leagues: the start/sit calls and the matchups."""

    calls: list[GradedCall]
    matchups: list[GradedMatchup]


def grade_all(
    weeks: Iterable[WeekReplay],
    slots: RosterSlots = DEFAULT_SLOTS,
    *,
    teams: int = DEFAULT_TEAMS,
    leagues: int = DEFAULT_LEAGUES,
    seed: int = DEFAULT_SEED,
) -> GradedLeagues:
    """Every call and every matchup across `leagues` made-up leagues of `teams` teams, in
    each week.

    The teams are paired in the order they were dealt, which is at random: the first with
    the second, the third with the fourth and so on. With an odd number of teams the last
    has no game. Each team starts the lineup the start/sit engine sets, and the chance to
    win is the one `sportstools matchups` gives two such lineups before kickoff.

    The same seed deals the same leagues, whichever other weeks are replayed with them.
    """
    calls: list[GradedCall] = []
    matchups: list[GradedMatchup] = []
    for week in weeks:
        for league in range(leagues):
            # Not for security: the seed only makes the made-up leagues repeatable.
            rng = random.Random(f"{seed}:{week.season}:{week.week}:{league}")  # noqa: S311
            dealt = []
            for roster in deal(week.players, slots, teams, rng):
                advice, outlooks = _advised(roster, slots)
                calls += _calls(roster, advice)
                dealt.append(_team(roster, advice, outlooks))
            matchups += [
                _matchup(week, dealt[index], dealt[index + 1])
                for index in range(0, len(dealt) - 1, 2)
            ]
    return GradedLeagues(calls, matchups)


def grade(
    weeks: Iterable[WeekReplay],
    slots: RosterSlots = DEFAULT_SLOTS,
    *,
    teams: int = DEFAULT_TEAMS,
    leagues: int = DEFAULT_LEAGUES,
    seed: int = DEFAULT_SEED,
) -> list[GradedCall]:
    """Every call made across `leagues` made-up leagues of `teams` teams, in each week.

    The same seed deals the same leagues, whichever other weeks are replayed with them.
    """
    return grade_all(weeks, slots, teams=teams, leagues=leagues, seed=seed).calls


def call_groups(slots: RosterSlots) -> dict[str, int]:
    """Which positions a start/sit call can set against each other, as a group for each.

    Two positions share a group when a starting slot takes both, or when a chain of such
    slots joins them: taking a starter out can move another starter into his slot and
    bring a player of a third position in.
    """
    group = {position: index for index, position in enumerate(POSITIONS)}
    for slot in playable_slots(slots):
        merged = {
            group[position]
            for position in RosterSlots.eligible_positions(slot)
            if position in group
        }
        group = {
            position: min(merged) if index in merged else index for position, index in group.items()
        }
    return group


def game_pairs(
    weeks: Iterable[WeekReplay], slots: RosterSlots = DEFAULT_SLOTS, *, teams: int = DEFAULT_TEAMS
) -> list[GradedPair]:
    """Every two rostered players in one game, whatever their positions.

    The players are the ones a made-up league of this shape holds each week, and a player
    without a spread has no miss to measure. Each pair has its two positions, so the chance
    to win can be checked against the link between, say, a quarterback and his own
    receivers, which no start/sit call sets against each other. The positions come in the
    order the projections list them.
    """
    pairs = []
    for week in weeks:
        games: dict[frozenset[str], list[GradedPlayer]] = defaultdict(list)
        for pool in rostered(week.players, slots, teams).values():
            for player in pool:
                if player.spread > 0.0:
                    games[frozenset((player.team, player.opponent))].append(player)
        for game in games.values():
            pairs += [
                GradedPair(
                    season=week.season,
                    week=week.week,
                    first=first.miss / first.spread,
                    second=second.miss / second.spread,
                    teammates=first.team == second.team,
                    positions=(first.position, second.position),
                )
                for first, second in combinations(game, 2)
            ]
    return pairs


def same_game_pairs(
    weeks: Iterable[WeekReplay], slots: RosterSlots = DEFAULT_SLOTS, *, teams: int = DEFAULT_TEAMS
) -> list[GradedPair]:
    """Every two rostered players in one game who could have met in one start/sit call.

    The players are the ones a made-up league of this shape holds each week. Two of them
    can meet in a call when a slot, or a chain of slots, takes both positions, and when
    one team can hold both: a league that rosters one kicker never chooses between two.
    Unlike the calls, the pairs do not depend on how the teams were dealt.
    """
    groups = call_groups(slots)
    counts = roster_counts(slots)
    return [
        pair
        for pair in game_pairs(weeks, slots, teams=teams)
        if groups[pair.positions[0]] == groups[pair.positions[1]]
        and not (pair.positions[0] == pair.positions[1] and counts[pair.positions[0]] <= 1)
    ]
