"""A draft as it is being held: whose turn each pick is, and who is left worth taking (#333).

The picks go in a set order. In a linear draft each round goes from the board's first column
to its last; in a snake draft the even rounds go back the other way. Each pick begins with the
roster of its column, as the draft's `slot_to_roster_id` says, and goes to another roster when
the draft's traded picks say so.

The players still there are ranked by their values in the league: before its season begins by
those of `preseason.py`, which has a forecast of its own, and after that by the league's own
(`values/worth.py`), which `sportstools values` shows too, with the players who have no game to go
by yet among them (`preseason.unplayed`). Here they count every week up to the league's last, and
there only those that may still bring the owner's team first, second or third place. A player who
cannot play again this season, and is worth nothing after it, goes last. Each player is also given
what he adds to the owner's lineup: the points over a replacement player that his best lineup
gains with him, over the weeks the values count, from the players the owner has already. A slot
nobody of his can fill counts as taken by a replacement player, so the first player at a position
adds his whole value, and one who would only sit on the bench adds nothing. Bench players count
nothing as cover.

Nothing here guesses who will still be there at the owner's next pick: the tool has no figures
on where players are taken.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from sportstools.lineup.optimizer import Option, best_lineup
from sportstools.sleeper.models import (
    LINEAR_DRAFT,
    SNAKE_DRAFT,
    Draft,
    DraftPick,
    RosterSlots,
    TradedPick,
)
from sportstools.values.worth import LeagueValues, PlayerValue

# The draft types whose picks go in a set order, which the assistant follows.
ORDERED_TYPES = (SNAKE_DRAFT, LINEAR_DRAFT)


@dataclass(frozen=True)
class Turn:
    """One pick of a draft: where it falls, and the roster that has it."""

    # The pick's number through the whole draft, from 1.
    number: int
    round: int
    # Its place within the round, from 1.
    in_round: int
    # The roster that makes it. None when Sleeper does not say whose column it is.
    roster_id: int | None

    @property
    def label(self) -> str:
        """The pick as drafters say it, round and place: "2.07"."""
        return f"{self.round}.{self.in_round:02}"


def column_of(draft_type: str | None, teams: int, round_: int, in_round: int) -> int:
    """The board's column that makes the `in_round`th pick of a round, from 1."""
    if draft_type == SNAKE_DRAFT and round_ % 2 == 0:
        return teams + 1 - in_round
    return in_round


def turns(draft: Draft, traded: Iterable[TradedPick] = ()) -> list[Turn] | None:
    """Every pick of a draft in order, with the roster that has each. None when the draft
    gives no number of teams or rounds, or its picks go in no set order, as an auction's."""
    teams, rounds = draft.settings.teams, draft.settings.rounds
    if not teams or not rounds or draft.type not in ORDERED_TYPES:
        return None
    # A traded pick is told by the draft's season, its round and the roster it began with.
    now_with = {
        (pick.round, pick.roster_id): pick.owner_id
        for pick in traded
        if pick.owner_id is not None and (draft.season is None or pick.season == draft.season)
    }
    found = []
    for round_ in range(1, rounds + 1):
        for in_round in range(1, teams + 1):
            first = draft.first_owner(column_of(draft.type, teams, round_, in_round))
            roster_id = now_with.get((round_, first), first) if first is not None else None
            found.append(Turn((round_ - 1) * teams + in_round, round_, in_round, roster_id))
    return found


@dataclass(frozen=True)
class Clock:
    """Where a draft stands: the pick being made now, and the owner's next one."""

    # None once every pick has been made.
    now: Turn | None
    # The owner's next pick, this one included. None when he has none left, or his roster is
    # not known.
    yours: Turn | None
    # How many picks are made before the owner's next one: 0 when he is on the clock.
    away: int | None


def clock(order: Sequence[Turn], made: Iterable[DraftPick], roster_id: int | None) -> Clock:
    """The first pick not yet made, and the owner's first one not yet made.

    A pick already listed, a keeper's included, is made, whatever its place: so a keeper
    league's board is read as Sleeper fills it in."""
    done = {pick.pick_no for pick in made}
    left = [turn for turn in order if turn.number not in done]
    now = left[0] if left else None
    if roster_id is None:
        return Clock(now, None, None)
    mine = next((turn for turn in left if turn.roster_id == roster_id), None)
    away = None if mine is None else left.index(mine)
    return Clock(now, mine, away)


def taken(picks: Iterable[DraftPick], rostered: Collection[str]) -> frozenset[str]:
    """Every player nobody can draft: those picked so far, and those on a roster already, as
    in a dynasty league's rookie draft or a keeper league's."""
    return frozenset(rostered) | {pick.player_id for pick in picks}


@dataclass(frozen=True)
class Available:
    """A player still there to be drafted, with what he adds to the owner's lineup."""

    value: PlayerValue
    # The points over a replacement player his best lineup gains with him, over the weeks the
    # values count.
    gain: float


def _slots(slots: Sequence[str]) -> list[frozenset[str]]:
    return [RosterSlots.eligible_positions(slot) for slot in slots]


def lineup_points(slots: Sequence[str], players: Iterable[PlayerValue]) -> float:
    """What the owner's best lineup of `players` adds over replacement players, over the weeks
    the values count. A slot left empty counts nothing, as one filled by a replacement player
    does, and a player worth less than one is left out."""
    eligible = _slots(slots)
    options = [
        Option(
            found.player_id,
            found.value,
            frozenset(i for i, takes in enumerate(eligible) if found.outlook.position in takes),
        )
        for found in players
        if found.value > 0
    ]
    chosen = best_lineup(len(eligible), options)
    worth = {option.player_id: option.points for option in options}
    return sum(worth[player_id] for player_id in chosen.values())


def available(
    values: LeagueValues,
    slots: Sequence[str],
    gone: Collection[str],
    yours: Collection[str],
    top: int,
) -> list[Available]:
    """The `top` most valuable players not in `gone`, best first, each with what he adds to
    a lineup of `yours`, the players the owner has already.

    One who plays in no week left and is worth nothing later comes after everybody else: his
    value is zero, and the players a team in this league would not start are below that.
    """
    here = (found for found in values.values if found.player_id not in gone)
    left = sorted(here, key=lambda found: not found.weeks and not found.later)[:top]
    held = [found for found in values.values if found.player_id in yours]
    now = lineup_points(slots, held)
    return [Available(found, lineup_points(slots, [*held, found]) - now) for found in left]


def valued_left(values: LeagueValues, gone: Collection[str]) -> int:
    """How many players with a value are not in `gone`, of whom `available` lists the first."""
    return sum(1 for found in values.values if found.player_id not in gone)


def unvalued_left(players: Iterable[str], values: LeagueValues, gone: Collection[str]) -> int:
    """How many of `players` are still there and have no value."""
    valued = {found.player_id for found in values.values}
    return sum(1 for player_id in players if player_id not in valued and player_id not in gone)


def picked_by(picks: Iterable[DraftPick], roster_id: int | None) -> list[DraftPick]:
    """The picks a roster has made, in order."""
    if roster_id is None:
        return []
    return sorted((pick for pick in picks if pick.roster_id == roster_id), key=lambda p: p.pick_no)


def latest(picks: Iterable[DraftPick], count: int) -> list[DraftPick]:
    """The last `count` picks made, the latest first."""
    return sorted(picks, key=lambda pick: pick.pick_no, reverse=True)[:count]


def players_by_id(values: LeagueValues) -> Mapping[str, PlayerValue]:
    return {found.player_id: found for found in values.values}
