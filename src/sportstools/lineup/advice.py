"""The recommended lineup for one team in one week, with a confidence and reasons for each call.

The lineup that maximizes expected points is chosen from the players who can still be
moved: the current starters and the bench. Players on the reserve and taxi lists are left
out, because starting one takes a roster move first.

Five things limit the choice:

- A player whose game has kicked off is locked where he is, in the lineup or on the bench.
  So is one whose NFL team let him go after his game this week, though another may have
  signed him for a game still to come.
- A player ruled out by his injury status, on a bye or with no NFL team is not started. Out
  and doubtful cover only the next week to be played, so in a later week he counts at his
  projection, with a warning.
- A starter without a projection is left where the owner has him, because there is nothing
  to compare him with. A bench player without one only fills a slot that would be empty.
- A player listed as questionable stays eligible, at his projection cut for that status for
  the next week to be played, with a warning.
- Once every game of the week has kicked off nobody can come in any more, so every starter is
  left where he is, one on a bye or with no NFL team among them. Until then such a starter is
  taken out even when nobody on the bench fits, since a free agent may still be picked up.

When the injury statuses are out of date, the same rules apply, because an old status is
still the best guess there is, but every reason that rests on a status says it is out of
date, so a call never presents an old status as a current fact.

The confidence in a call is the probability that the starter outscores the best
alternative: the player who would come into the lineup if the starter were taken out.
Two players in the same game are linked by `SAME_GAME_LINK`, or by a team defence's own links
(`confidence.same_game_link`).

A change to the lineup is about who starts: a player who comes in, the player who goes
out, or both. A starter who stays in the lineup is never a change, whichever slot he ends
up in. When the player coming in only fits a slot another starter holds, that starter
moves, and the move is recorded with the change it makes room for.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from itertools import combinations

from sportstools.lineup.confidence import (
    SAME_GAME_LINK,
    chance_to_outscore,
    is_coin_flip,
    same_game_link,
)
from sportstools.lineup.optimizer import Option, best_lineup
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.sleeper.models import RosterSlots

# A projection resting on fewer past games than this is called out as uncertain.
THIN_HISTORY = 4

# Added to a bench player's points to find the starter he would replace. Larger than any
# real lineup's total, so the best lineup that includes him is found.
_FORCE = 10_000.0


class Status(StrEnum):
    AVAILABLE = "available"
    STARTED = "started"
    NO_TEAM = "no team"
    OUT = "out"
    BYE = "bye"
    UNPROJECTED = "unprojected"


@dataclass(frozen=True)
class Candidate:
    """A player who starts now or sits on the bench, and whether he can be moved."""

    outlook: PlayerOutlook
    status: Status
    # The index of the slot he starts in now. None on the bench.
    slot: int | None = None

    @property
    def player_id(self) -> str:
        return self.outlook.player_id

    @property
    def name(self) -> str:
        return self.outlook.name

    @property
    def expected(self) -> float:
        """The points he is expected to add to a lineup he starts in."""
        if self.outlook.bye or is_ruled_out(self.outlook):
            return 0.0
        return self.outlook.points or 0.0


@dataclass(frozen=True)
class Call:
    """Who to start in one slot."""

    slot: str
    # None when nobody available can fill the slot.
    player: PlayerOutlook | None
    status: Status | None
    # Who is in the slot now.
    was: PlayerOutlook | None
    # Whether the call changes who starts: the player comes in from the bench, or the
    # starter in the slot leaves the lineup and nobody can replace him. A starter who only
    # moves here from another slot is not a change.
    changed: bool
    # The slot he starts in now, when he moves here from another one.
    moved_from: str | None
    # The player who would come into the lineup if the starter were taken out.
    alternative: PlayerOutlook | None
    # The probability the starter outscores the alternative. None without both projections.
    confidence: float | None
    reasons: tuple[str, ...]

    @property
    def coin_flip(self) -> bool:
        return self.confidence is not None and is_coin_flip(self.confidence)


@dataclass(frozen=True)
class BenchCall:
    """Why a player sits."""

    player: PlayerOutlook
    status: Status
    # The starter he would replace if he were started, and the slot that starter is in.
    instead_of: PlayerOutlook | None
    slot: str | None
    # The probability he outscores that starter.
    chance: float | None
    reasons: tuple[str, ...]

    @property
    def coin_flip(self) -> bool:
        return self.chance is not None and is_coin_flip(self.chance)


@dataclass(frozen=True)
class Move:
    """A starter who stays in the lineup but changes slot, to make room for a change."""

    player: PlayerOutlook
    from_slot: str
    to_slot: str


@dataclass(frozen=True)
class Change:
    """A player to bring in, the player he replaces, or both."""

    # The slot the player coming in takes, or the slot the player going out leaves empty.
    slot: str
    # None when a starter comes out and nobody can replace him.
    start: PlayerOutlook | None
    # None when the player coming in fills a slot that is empty now.
    sit: PlayerOutlook | None
    # The expected points the change adds.
    gain: float
    # The starters who change slot so that the player coming in fits, in the order to make
    # the moves in. Each of them starts before and after.
    moves: tuple[Move, ...] = ()
    # The probability the player coming in outscores the one going out. None when the two
    # cannot be compared: nobody goes out or comes in, or one of them is ruled out, on a
    # bye, or without an NFL team or a projection.
    chance: float | None = None

    @property
    def coin_flip(self) -> bool:
        """Whether the change is as likely to cost points as to add them."""
        return self.chance is not None and is_coin_flip(self.chance)


@dataclass(frozen=True)
class Advice:
    calls: tuple[Call, ...]
    bench: tuple[BenchCall, ...]
    # Who to bring in and who to take out. Empty when the same players start as now.
    changes: tuple[Change, ...]
    # The expected points of the lineup as it is now, and as recommended.
    current_points: float
    recommended_points: float
    # Whether the injury statuses the calls rest on are out of date.
    stale_statuses: bool = False

    @property
    def gain(self) -> float:
        return self.recommended_points - self.current_points

    @property
    def moves(self) -> tuple[Move, ...]:
        """Every starter who changes slot. Each move belongs to the change it makes room for."""
        return tuple(move for change in self.changes for move in change.moves)


def is_ruled_out(outlook: PlayerOutlook) -> bool:
    return outlook.ruled_out


def classify(outlook: PlayerOutlook, now: datetime) -> Status:
    """Whether a player can be moved and started. `now` must carry a time zone."""
    if outlook.played or (outlook.kickoff is not None and outlook.kickoff <= now):
        return Status.STARTED
    # Ahead of his injury: with no team he will not play, whatever his status becomes. Between
    # seasons one with no team may keep his rate, and then he counts.
    if outlook.teamless and outlook.points is None:
        return Status.NO_TEAM
    if is_ruled_out(outlook):
        return Status.OUT
    if outlook.bye:
        return Status.BYE
    if outlook.points is None or outlook.spread is None:
        return Status.UNPROJECTED
    return Status.AVAILABLE


def advise(
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    now: datetime,
    *,
    stale_statuses: bool = False,
    locked: bool = False,
) -> Advice:
    """The recommended lineup for a team, given each player's outlook for the week.

    `stale_statuses` says that the injury statuses in the outlooks are out of date, and
    `locked` that every game of the week has kicked off. The lineup is then recommended as it
    is set, with no changes. The outlooks cannot say so, since they hold only the team's own
    players' games.
    """
    plan = _Plan(lineup, outlooks, now, stale_statuses=stale_statuses, locked=locked)
    return Advice(
        calls=plan.calls(),
        bench=plan.bench_calls(),
        changes=plan.changes(),
        current_points=sum(candidate.expected for candidate in plan.current.values()),
        recommended_points=sum(plan.candidates[item].expected for item in plan.chosen.values()),
        stale_statuses=stale_statuses,
    )


def best_starters(
    lineup: TeamLineup, outlooks: Mapping[str, PlayerOutlook], now: datetime
) -> tuple[Candidate | None, ...]:
    """The recommended starter for each slot, without the comparisons behind each call.

    It follows the same rules as `advise` and costs far less, for callers that compare many
    versions of a roster. None marks a slot nobody available can fill.
    """
    return _Plan(lineup, outlooks, now).lineup()


# A best lineup, the starter for each slot. None marks a slot nobody available can fill.
Starters = tuple[Candidate | None, ...]


@dataclass(frozen=True)
class Absences:
    """The best lineup, and the best lineups without players who could miss the game."""

    full: Starters
    # The best lineup without each starter, by player id.
    alone: Mapping[str, Starters]
    # The best lineup without two players at once, by their player ids in order.
    pairs: Mapping[tuple[str, str], Starters]
    # What the best lineup is expected to lose when each player misses the game on his own
    # at his chance, with every number of absences at once counted, where the open slots
    # are nested (`best_starters_absent`). None where it was not worked out.
    shortfall: float | None = None
    # Every player on the team who could start or come in, with his expected points, by
    # player id: those in no lineup above too, such as a backup who plays only when several
    # miss at once.
    players: Mapping[str, float] = field(default_factory=dict)


def best_starters_without(
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    now: datetime,
    absent: Callable[[Candidate], bool],
) -> tuple[Starters, dict[str, Starters]]:
    """The recommended starter for each slot, and the best lineup without each starter that
    `absent` picks, by player id.

    Each lineup without a starter is the one `best_starters` gives for the team without
    him, at less cost, since the team's players are judged once. A starter who stays in his
    slot because his game has started or he has no projection is never picked.
    """
    found = _absences(_Plan(lineup, outlooks, now), absent, pairs=False)
    return found.full, dict(found.alone)


def best_starters_absent(  # noqa: PLR0913 - the chance is named
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    now: datetime,
    absent: Callable[[Candidate], bool],
    *,
    pairs: bool = True,
    chance: Callable[[Candidate], float] | None = None,
) -> Absences:
    """The recommended starter for each slot, the best lineup without each starter that
    `absent` picks, and, with `pairs`, the best lineup without two of the players it picks
    at once where their absences meet.

    Two absences meet when the lineups without each share a slot whose starter changes or a
    player who comes in, or when one of the two comes in for the other. Two that do not
    meet cost the lineup together what they cost apart, since the changes for one can be
    made beside the changes for the other, and losing a player never makes the others
    worth more; so only those that meet are worked out. A bench player can be one of the
    two only with a starter he comes in for. Each lineup is the one `best_starters` gives
    for the team without those players.

    With `chance`, each player's chance of missing the game, the lineup's expected loss to
    absences is worked out exactly where the open slots are nested (`_shortfall`),
    and then no pairs are worked out, since the expected loss counts them already.
    """
    plan = _Plan(lineup, outlooks, now)
    shortfall = None if chance is None else _shortfall(plan, chance)
    found = _absences(plan, absent, pairs=pairs and shortfall is None)
    return replace(found, shortfall=shortfall)


def _absences(plan: _Plan, absent: Callable[[Candidate], bool], *, pairs: bool) -> Absences:
    """The best lineups of `plan` without the players `absent` picks: each starter alone,
    and, with `pairs`, two whose absences meet."""
    full = plan.lineup()
    fixed = set(plan.fixed.values())
    options = plan._options(fillers=True)
    keep = {index: candidate.player_id for index, candidate in plan.current.items()}

    def solve(gone: frozenset[str]) -> Starters:
        chosen = plan._solve(
            [option for option in options if option.player_id not in gone],
            {index: other for index, other in keep.items() if other not in gone},
        )
        return plan.lineup(chosen)

    alone = {
        candidate.player_id: solve(frozenset({candidate.player_id}))
        for candidate in full
        if candidate is not None and candidate.player_id not in fixed and absent(candidate)
    }
    found: dict[tuple[str, str], Starters] = {}
    if pairs:
        for first, second in _meeting(full, alone, plan, absent):
            found[(first, second)] = solve(frozenset({first, second}))
    players = {player_id: each.expected for player_id, each in plan.candidates.items()}
    return Absences(full, alone, found, players=players)


def _meeting(
    full: Starters, alone: Mapping[str, Starters], plan: _Plan, absent: Callable[[Candidate], bool]
) -> list[tuple[str, str]]:
    """The pairs of players `absent` picks whose absences meet, each in order."""
    ids = [candidate.player_id if candidate else None for candidate in full]
    starting = {player_id for player_id in ids if player_id}
    touched = {}
    entering = {}
    for player_id, without in alone.items():
        now = [candidate.player_id if candidate else None for candidate in without]
        pairs = enumerate(zip(ids, now, strict=True))
        touched[player_id] = {index for index, (was, then) in pairs if was != then}
        entering[player_id] = {other for other in now if other and other not in starting}
    meeting = set()
    starters = sorted(alone)
    for index, first in enumerate(starters):
        for second in starters[index + 1 :]:
            if touched[first] & touched[second] or entering[first] & entering[second]:
                meeting.add((first, second))
        for other in entering[first]:
            if absent(plan.candidates[other]):
                meeting.add((min(first, other), max(first, other)))
    return sorted(meeting)


# A player as the expected loss counts him: his points, his chance of missing the game, and
# the kinds of open slot he may fill, the one that takes fewest positions first.
_Entry = tuple[float, float, tuple[frozenset[str], ...]]


def _shortfall(plan: _Plan, chance: Callable[[Candidate], float]) -> float | None:
    """What the best lineup of `plan` is expected to lose when each player misses the game
    on his own at his `chance`, with every number of absences at once counted, or None
    when its open slots are not nested.

    The open slots are nested when any two kinds of them take positions that do not overlap,
    or one takes every position the other does: a running back slot and a flex, a flex and a
    superflex. Then taking the players best first, each into the open slot that takes the
    fewest positions among those that take his, gives the best lineup, since a slot that
    takes fewer positions is never worth more to a player further down. So the expected
    points follow from going through the players best first, keeping the chance of each
    count of filled slots of each kind: no lineup has to be worked out for any set of
    absences. A starter in a slot his position does not take, whom only `best_starters`
    lets stay there, makes the slots not nested.
    """
    open_slots = [index for index in range(len(plan.slots)) if index not in plan.fixed]
    takes = {index: RosterSlots.eligible_positions(plan.slots[index]) for index in open_slots}
    kinds = sorted(set(takes.values()), key=lambda kind: (len(kind), sorted(kind)))
    if any(first & second and not first <= second for first, second in combinations(kinds, 2)):
        return None
    capacity = Counter(takes.values())
    groups: dict[frozenset[str], list[_Entry]] = defaultdict(list)
    for option in plan._options(fillers=False):
        candidate = plan.candidates[option.player_id]
        position = candidate.outlook.position
        path = tuple(kind for kind in kinds if position in kind)
        if option.slots != {index for index in open_slots if takes[index] in path}:
            return None
        if path and option.points > 0:
            # The kind that takes most positions names the slots he shares with others.
            groups[path[-1]].append((option.points, chance(candidate), path))
    return sum(_group_shortfall(entries, capacity) for entries in groups.values())


def _group_shortfall(entries: Iterable[_Entry], capacity: Mapping[frozenset[str], int]) -> float:
    """What the slots some players share are expected to lose to absences, from the players
    best first, each into the first open kind of slot of his."""
    ordered = sorted(entries, key=lambda entry: -entry[0])
    kinds = sorted({kind for _, _, path in ordered for kind in path}, key=sorted)
    place = {kind: index for index, kind in enumerate(kinds)}
    room = [capacity[kind] for kind in kinds]
    full = 0.0
    filled = [0] * len(kinds)
    # For each count of filled slots of each kind: its chance, and the expected points of
    # the players placed, counted only where those are the counts.
    found: dict[tuple[int, ...], tuple[float, float]] = {tuple(filled): (1.0, 0.0)}
    for points, miss, path in ordered:
        if (first := _first_open(path, place, room, filled)) is not None:
            full += points
            filled[first] += 1
        after: dict[tuple[int, ...], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for counts, (chance_of, expected) in found.items():
            if miss > 0:
                same = after[counts]
                same[0] += chance_of * miss
                same[1] += expected * miss
            open_kind = _first_open(path, place, room, counts)
            plays = 1.0 - miss
            if open_kind is None:
                same = after[counts]
                same[0] += chance_of * plays
                same[1] += expected * plays
                continue
            placed = after[(*counts[:open_kind], counts[open_kind] + 1, *counts[open_kind + 1 :])]
            placed[0] += chance_of * plays
            placed[1] += (expected + chance_of * points) * plays
        found = {counts: (each[0], each[1]) for counts, each in after.items()}
    return full - sum(expected for _, expected in found.values())


def _first_open(
    path: Iterable[frozenset[str]],
    place: Mapping[frozenset[str], int],
    room: Sequence[int],
    filled: Sequence[int],
) -> int | None:
    """The first kind of slot on a player's path with a slot left, by its index."""
    return next((place[kind] for kind in path if filled[place[kind]] < room[place[kind]]), None)


def _listed_once(lineup: TeamLineup) -> tuple[dict[int, LineupPlayer], list[LineupPlayer]]:
    """The team's starters by slot index and its bench, with each player in one place: the
    first slot that lists him, or else the bench.

    A lineup from Sleeper never lists a player twice, but one put together otherwise may,
    and then a slot that lists him again is read as empty.
    """
    seen: set[str] = set()
    starting: dict[int, LineupPlayer] = {}
    for index, item in enumerate(lineup.starters):
        if item.player is not None and item.player.player_id not in seen:
            seen.add(item.player.player_id)
            starting[index] = item.player
    bench = []
    for player in lineup.bench:
        if player.player_id not in seen:
            seen.add(player.player_id)
            bench.append(player)
    return starting, bench


def _outlook(player: LineupPlayer, outlooks: Mapping[str, PlayerOutlook]) -> PlayerOutlook:
    """The player's outlook, or one without a projection when none was given."""
    return outlooks.get(player.player_id) or PlayerOutlook(
        player.player_id, player.name, player.position, player.team, player.injury_status
    )


def _unavailable(candidate: Candidate, *, stale: bool = False) -> str | None:
    """Why a player cannot be started, as the end of a sentence about him.

    `stale` says that the player list, with his injury status and his team, is out of date.
    """
    if candidate.status is Status.STARTED:
        played = candidate.outlook.played
        why = "he has already played this week" if played else "his game has started"
        return f"is locked, because {why}"
    if candidate.status is Status.NO_TEAM:
        return (
            "has no NFL team, by a player list that is out of date" if stale else "has no NFL team"
        )
    if candidate.outlook.bye:
        # Ahead of his injury: he has no game, whatever his status becomes.
        return "is on a bye"
    if candidate.status is Status.OUT:
        status = candidate.outlook.injury_status
        return (
            f"is listed {status}, by a status that is out of date"
            if stale
            else (f"is listed {status}")
        )
    if candidate.status is Status.UNPROJECTED:
        return "has no projection"
    return None


def _chance(first: Candidate, second: Candidate) -> float:
    """The probability the first player outscores the second. Both must be available."""
    return chance_to_outscore(
        first.expected,
        first.outlook.spread or 0.0,
        second.expected,
        second.outlook.spread or 0.0,
        _link(first.outlook, second.outlook),
    )


def _link(first: PlayerOutlook, second: PlayerOutlook) -> float:
    """The link between two players' scores: none unless they play in the same game."""
    if not first.same_game(second):
        return 0.0
    return same_game_link(
        (first.position, first.team), (second.position, second.team), SAME_GAME_LINK
    )


def _swap_chance(newcomer: Candidate, leaver: Candidate | None) -> float | None:
    """The probability a player coming into the lineup outscores the one he replaces."""
    if leaver is None:
        return None
    if newcomer.status is not Status.AVAILABLE or leaver.status is not Status.AVAILABLE:
        return None
    return _chance(newcomer, leaver)


def _close_call(first: Candidate, second: Candidate) -> str:
    return (
        "That gap is small next to how far these projections usually miss "
        f"(about {first.outlook.spread:.1f} and {second.outlook.spread:.1f} points), "
        "so this is close to a coin flip."
    )


def _questionable_reasons(candidate: Candidate) -> list[str]:
    """How being listed questionable cuts his projection. The other player in the call
    says so on his own card."""
    reason = candidate.outlook.questionable_reason()
    return [reason] if reason and candidate.status is Status.AVAILABLE else []


def _covering_reasons(ahead: Candidate, behind: Candidate | None) -> list[str]:
    """What absent teammates add to either player's projection, and whether the call
    between them turns on it."""
    reasons = [
        reason
        for candidate in (ahead, behind)
        if candidate is not None and (reason := candidate.outlook.covering_reason())
    ]
    if reasons and behind is not None and _alone(ahead) < _alone(behind):
        reasons.append(
            f"This call rests on those absences: without them {behind.name} would be "
            f"projected ahead of {ahead.name}."
        )
    return reasons


def _alone(candidate: Candidate) -> float:
    """His expected points without the chances of absent teammates."""
    return candidate.expected - (candidate.outlook.covering_points if candidate.expected else 0.0)


@dataclass(frozen=True)
class _Arrival:
    """How a player coming into the lineup fits."""

    # The player who leaves the lineup. None when the slots end at one that was empty.
    leaver: Candidate | None
    # The starters who change slot on the way, the first to move first.
    moves: tuple[Move, ...]


class _Plan:
    """The best lineup for one team, and the comparisons behind each call."""

    def __init__(
        self,
        lineup: TeamLineup,
        outlooks: Mapping[str, PlayerOutlook],
        now: datetime,
        *,
        stale_statuses: bool = False,
        locked: bool = False,
    ) -> None:
        self.stale = stale_statuses
        self.locked = locked
        self.slots = tuple(item.slot for item in lineup.starters)
        starting, benched = _listed_once(lineup)
        # The current starters by slot index. An empty slot has no entry.
        self.current = {
            index: Candidate(outlook, classify(outlook, now), index)
            for index, player in starting.items()
            for outlook in [_outlook(player, outlooks)]
        }
        self.bench = [
            Candidate(outlook, classify(outlook, now))
            for player in benched
            for outlook in [_outlook(player, outlooks)]
        ]
        self.candidates = {
            candidate.player_id: candidate for candidate in (*self.current.values(), *self.bench)
        }
        # Starters who stay where they are: their game has started, or they cannot be judged.
        # Once the week is locked that is every starter.
        self.fixed = {
            index: candidate.player_id
            for index, candidate in self.current.items()
            if locked or candidate.status in (Status.STARTED, Status.UNPROJECTED)
        }
        keep = {index: candidate.player_id for index, candidate in self.current.items()}
        self.chosen = self._solve(self._options(fillers=True), keep)
        self.slot_of = {player_id: index for index, player_id in self.chosen.items()}
        self._arrivals = self._find_arrivals()
        # For each starter who changes slot, the player he makes room for.
        self._room_for = {
            move.player.player_id: self.candidates[player_id]
            for player_id, arrival in self._arrivals.items()
            for move in arrival.moves
        }

    def lineup(self, chosen: Mapping[int, str] | None = None) -> tuple[Candidate | None, ...]:
        """The starter for each slot, of the best lineup or of `chosen`. None marks a slot
        nobody fills."""
        chosen = self.chosen if chosen is None else chosen
        return tuple(
            self.candidates[chosen[index]] if index in chosen else None
            for index in range(len(self.slots))
        )

    def _eligible(self, candidate: Candidate) -> frozenset[int]:
        """The open slots a player may fill: those for his position, and the one he is in."""
        return frozenset(
            index
            for index, slot in enumerate(self.slots)
            if index not in self.fixed
            and (
                index == candidate.slot
                or candidate.outlook.position in RosterSlots.eligible_positions(slot)
            )
        )

    def _options(self, *, fillers: bool) -> list[Option]:
        """The players who may be started, which is nobody once the week is locked. `fillers`
        adds bench players with no projection."""
        if self.locked:
            return []
        fixed = set(self.fixed.values())
        return [
            Option(candidate.player_id, candidate.expected, self._eligible(candidate))
            for candidate in self.candidates.values()
            if candidate.player_id not in fixed
            and (
                candidate.status is Status.AVAILABLE
                or (fillers and candidate.status is Status.UNPROJECTED)
            )
        ]

    def _solve(self, options: list[Option], keep: Mapping[int, str]) -> dict[int, str]:
        return self.fixed | best_lineup(len(self.slots), options, keep)

    def _find_arrivals(self) -> dict[str, _Arrival]:
        """For each player coming into the lineup, who leaves it and who moves to fit him.

        The newcomer's slot may belong to a starter who moves to another slot, so the
        moves are followed until they reach a player who leaves or a slot that was empty.
        Every starter who changes slot is on one newcomer's path: the optimizer leaves a
        starter where he is unless a newcomer needs his slot.

        Each player is read once, so each move on a path reaches a slot it has not passed,
        and a path has fewer moves than the lineup has slots. Whatever it is given, the loop
        makes no more moves than there are slots, so it always ends.
        """
        arrivals: dict[str, _Arrival] = {}
        for index, player_id in sorted(self.chosen.items()):
            if self.candidates[player_id].slot is not None:
                continue
            moves: list[Move] = []
            source, leaver = index, self.current.get(index)
            while (
                leaver is not None
                and leaver.player_id in self.slot_of
                and len(moves) < len(self.slots)
            ):
                target = self.slot_of[leaver.player_id]
                moves.append(Move(leaver.outlook, self.slots[source], self.slots[target]))
                source, leaver = target, self.current.get(target)
            # The last starter on the path moves first, into the slot that is given up.
            arrivals[player_id] = _Arrival(leaver, tuple(reversed(moves)))
        return arrivals

    def _alternative(self, player_id: str) -> Candidate | None:
        """The player who would come into the lineup if this starter were taken out."""
        options = [
            option for option in self._options(fillers=False) if option.player_id != player_id
        ]
        without = self._solve(options, self.chosen)
        newcomers = [
            self.candidates[other] for other in without.values() if other not in self.slot_of
        ]
        return max(newcomers, key=lambda candidate: candidate.expected, default=None)

    def _displaced_by(self, player_id: str) -> Candidate | None:
        """The starter who would leave the lineup if this bench player were started."""
        options = [
            replace(option, points=option.points + _FORCE)
            if option.player_id == player_id
            else option
            for option in self._options(fillers=True)
        ]
        forced = self._solve(options, self.chosen)
        if player_id not in forced.values():
            return None
        staying = set(forced.values())
        leavers = [self.candidates[other] for other in self.chosen.values() if other not in staying]
        return min(leavers, key=lambda candidate: candidate.expected, default=None)

    def calls(self) -> tuple[Call, ...]:
        return tuple(self._call(index) for index in range(len(self.slots)))

    def _call(self, index: int) -> Call:
        was = self.current.get(index)
        player_id = self.chosen.get(index)
        if player_id is None:
            return Call(
                slot=self.slots[index],
                player=None,
                status=None,
                was=was.outlook if was else None,
                changed=was is not None and was.player_id not in self.slot_of,
                moved_from=None,
                alternative=None,
                confidence=None,
                reasons=self._empty_reasons(was),
            )
        starter = self.candidates[player_id]
        judged = starter.status is Status.AVAILABLE
        alternative = self._alternative(player_id) if judged else None
        confidence = _chance(starter, alternative) if alternative else None
        return Call(
            slot=self.slots[index],
            player=starter.outlook,
            status=starter.status,
            was=was.outlook if was else None,
            changed=starter.slot is None,
            moved_from=self._moved_from(starter, index),
            alternative=alternative.outlook if alternative else None,
            confidence=confidence,
            reasons=(
                self._start_reasons(starter, alternative, confidence)
                if judged
                else self._held_reasons(starter)
            ),
        )

    def _moved_from(self, starter: Candidate, index: int) -> str | None:
        """The slot a starter is in now, when the recommended lineup has him in another."""
        if starter.slot is None or starter.slot == index:
            return None
        return self.slots[starter.slot]

    def _empty_reasons(self, was: Candidate | None) -> tuple[str, ...]:
        reasons = ["Nobody available can fill this slot."]
        if was is not None and was.player_id not in self.slot_of:
            reasons.append(f"{was.name} {_unavailable(was, stale=self.stale)}.")
        return tuple(reasons)

    def _held_reasons(self, starter: Candidate) -> tuple[str, ...]:
        """The reasons for a starter the optimizer did not choose between."""
        if starter.status is Status.STARTED:
            # One let go after his game has no game now, and may show as on a new team's bye.
            played = starter.outlook.played
            began = "He has already played this week" if played else "His game has started"
            return (f"{began}, so this slot is locked.",)
        if starter.status is not Status.UNPROJECTED:
            # He cannot play, so he is only kept because the week is locked.
            return (
                f"He {_unavailable(starter, stale=self.stale)}.",
                "Every game this week has kicked off, so nobody can come in for him.",
            )
        if starter.slot is not None:
            return ("There is no projection for him, so he is left where you have him.",)
        return ("There is no projection for him, but the slot would otherwise be empty.",)

    def _start_reasons(
        self, starter: Candidate, alternative: Candidate | None, confidence: float | None
    ) -> tuple[str, ...]:
        reasons = []
        if starter.slot is None:
            reasons.append(self._arrival(starter))
        elif starter.player_id in self._room_for:
            newcomer = self._room_for[starter.player_id]
            reasons.append(
                f"Already in your lineup at {self.slots[starter.slot]}. He moves here to "
                f"make room for {newcomer.name}."
            )
        if alternative is None:
            reasons.append("Nobody available on the bench can take his place.")
        else:
            gap = starter.expected - alternative.expected
            reasons.append(
                f"Projected for {starter.expected:.1f} points, {gap:.1f} more than "
                f"{alternative.name}, who would come into the lineup in his place."
            )
            if confidence is not None and is_coin_flip(confidence):
                reasons.append(_close_call(starter, alternative))
        reasons += _covering_reasons(starter, alternative)
        reasons += _questionable_reasons(starter)
        status = starter.outlook.injury_status
        if status:
            fallback = f" If he is not, start {alternative.name}." if alternative else ""
            listed = (
                f"Listed {status} by a status that is out of date"
                if self.stale
                else (f"Listed {status}")
            )
            reasons.append(f"{listed}: check that he is active before kickoff.{fallback}")
        if starter.outlook.games < THIN_HISTORY:
            games = starter.outlook.games
            reasons.append(
                f"His projection rests on only {games} past game{'' if games == 1 else 's'}."
            )
        return tuple(reasons)

    def _arrival(self, starter: Candidate) -> str:
        """Who a player coming into the lineup replaces, and why that player leaves."""
        arrival = self._arrivals[starter.player_id]
        leaver = arrival.leaver
        if leaver is None and arrival.moves:
            return "Comes in with nobody going out, because a slot is empty now."
        if leaver is None:
            return "Fills a slot that is empty now."
        why = _unavailable(leaver, stale=self.stale) or (
            f"is projected for {leaver.expected:.1f} points"
        )
        return f"Replaces {leaver.name}, who {why}."

    def bench_calls(self) -> tuple[BenchCall, ...]:
        sitting = [
            candidate
            for candidate in self.candidates.values()
            if candidate.player_id not in self.slot_of
        ]
        calls = [self._bench_call(candidate) for candidate in sitting]
        # The closest calls first, then the players with nobody to be compared with.
        calls.sort(key=lambda call: (call.chance is None, -(call.chance or 0.0)))
        return tuple(calls)

    def _bench_call(self, candidate: Candidate) -> BenchCall:
        why = _unavailable(candidate, stale=self.stale)
        if why is not None:
            reasons = [f"He {why}."]
            if self.stale and candidate.status is Status.OUT and not candidate.outlook.bye:
                reasons.append("Check his status before kickoff: he may be able to play.")
            return BenchCall(candidate.outlook, candidate.status, None, None, None, tuple(reasons))
        starter = self._displaced_by(candidate.player_id)
        # A starter without a projection cannot be compared with him either.
        if starter is None or starter.status is not Status.AVAILABLE:
            return BenchCall(
                candidate.outlook,
                candidate.status,
                None,
                None,
                None,
                ("Every slot he could fill is locked or better left as it is.",),
            )
        slot = self.slots[self.slot_of[starter.player_id]]
        chance = _chance(candidate, starter)
        gap = starter.expected - candidate.expected
        reasons = [
            f"Projected for {candidate.expected:.1f} points, {gap:.1f} fewer than "
            f"{starter.name} at {slot}."
        ]
        if is_coin_flip(chance):
            reasons.append(_close_call(candidate, starter))
        reasons += _covering_reasons(starter, candidate)
        reasons += _questionable_reasons(candidate)
        return BenchCall(
            candidate.outlook, candidate.status, starter.outlook, slot, chance, tuple(reasons)
        )

    def changes(self) -> tuple[Change, ...]:
        changes = []
        for player_id, arrival in self._arrivals.items():
            starter, leaver = self.candidates[player_id], arrival.leaver
            changes.append(
                Change(
                    slot=self.slots[self.slot_of[player_id]],
                    start=starter.outlook,
                    sit=leaver.outlook if leaver else None,
                    gain=starter.expected - (leaver.expected if leaver else 0.0),
                    moves=arrival.moves,
                    chance=_swap_chance(starter, leaver),
                )
            )
        replaced = {
            arrival.leaver.player_id for arrival in self._arrivals.values() if arrival.leaver
        }
        for index, candidate in sorted(self.current.items()):
            if candidate.player_id not in self.slot_of and candidate.player_id not in replaced:
                changes.append(
                    Change(self.slots[index], None, candidate.outlook, -candidate.expected)
                )
        return tuple(changes)
