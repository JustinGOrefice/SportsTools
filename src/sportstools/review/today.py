"""What the players and picks of a league are worth today, for the draft and trade reviews.

The reviews grade on what has been scored. Beside that they can show what a player is worth
today, by the values of `values/`: his value over a replacement player for the rest of this
season, and in a dynasty league his later value too, for the seasons after it. A pick that
has not been used is worth its value from `values/picks.py`.

A draft's picks are also set against what each was worth on draft day, by its place in the
draft:

- **In a dynasty league's rookie draft**, the pick's worth from `values/rookies.py` by its
  number in the whole draft: what the rookies taken there went on to add, on the scale of a
  player's later value.
- **In any other draft**, what the pick's place at the position is worth today. A player who
  was the Nth running back taken is set against the Nth most valuable running back today, so
  his place said what he would be worth and his own value says what he is.

Both sides are worth today on the same scale, so a pick whose player is worth more than its
place rose, and one worth less fell. Neither is the decision as it stood on draft day: an
injury counts against a pick as much as a bad choice does.

The values are worked out elsewhere and handed in, so the reviews need no projections of
their own.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sportstools.review.draft import Pick
from sportstools.sleeper.models import TradedPick
from sportstools.values.picks import PickValue
from sportstools.values.rookies import pick_worths
from sportstools.values.worth import LeagueValues, Replacement


def _rounded(amount: float) -> float:
    """A worth, to the two decimal places the reviews give figures to."""
    return round(amount, 2)


@dataclass(frozen=True)
class Worth:
    """What one player is worth today, over a replacement player."""

    # For the rest of this season. Zero once the season is over.
    season: float
    # For the seasons after this one, in a dynasty league. None where they do not count.
    later: float | None = None

    @property
    def total(self) -> float:
        return _rounded(self.season + (self.later or 0.0))


@dataclass(frozen=True)
class Today:
    """What a league's players and rookie picks are worth today."""

    # Each valued player's worth and position, by Sleeper id. A player who is not valued,
    # such as a player with no projection, is not here.
    worths: Mapping[str, Worth]
    positions: Mapping[str, str]
    # Whether the seasons after this one count: in a dynasty league, with no cap on them.
    counts_later: bool = False
    # Whether this season is over, so that only the seasons after it count.
    ended: bool = False
    # The league's replacement players by points a game, which a rookie pick's worth goes
    # by. Empty where rookie picks are not valued.
    rates: Mapping[str, Replacement] = field(default_factory=dict)
    # The league's rookie picks still to be made, valued, by season, round and the roster
    # each began with.
    picks: Mapping[tuple[int, int, int], PickValue] = field(default_factory=dict)
    # Why some picks, or all of them, have no value, in words.
    missing: tuple[str, ...] = ()
    # In a league that cuts a team each week, the week whose matchups Sleeper did not give, so
    # that the later ones count in full (`LeagueValues.unread_week`). None otherwise.
    unread_week: int | None = None

    def worth(self, player_id: str) -> Worth | None:
        return self.worths.get(player_id)

    def ranked(self, position: str, leaving_out: Collection[str] = ()) -> list[float]:
        """What the players at a position are worth today, the most valuable first, without
        the players in `leaving_out`."""
        found = [
            worth.total
            for player_id, worth in self.worths.items()
            if self.positions.get(player_id) == position and player_id not in leaving_out
        ]
        return sorted(found, reverse=True)

    def pick(self, traded: TradedPick) -> PickValue | None:
        """A pick that changed hands, as it is valued today. None when it is no pick still to
        come, or has no value."""
        if not traded.season.isdigit():
            return None
        return self.picks.get((int(traded.season), traded.round, traded.roster_id))


def league_today(
    values: LeagueValues, picks: Iterable[PickValue] = (), missing: Sequence[str] = ()
) -> Today:
    """A league's worth today, from its values and its rookie picks, valued."""
    worths = {value.player_id: Worth(_rounded(value.value), value.later) for value in values.values}
    positions = {
        value.player_id: value.outlook.position
        for value in values.values
        if value.outlook.position is not None
    }
    counts_later = values.counts_later and values.later_cap is None
    return Today(
        worths,
        positions,
        counts_later=counts_later,
        ended=values.ended is not None,
        rates=dict(values.rates) if counts_later else {},
        picks={
            (found.pick.season, found.pick.round, found.pick.first_owner): found for found in picks
        },
        missing=tuple(missing),
        unread_week=values.unread_week,
    )


@dataclass(frozen=True)
class PickWorth:
    """One pick of a draft on draft day against today."""

    # What its place in the draft was worth. None for a keeper, who was not picked from the
    # board, and for a player whose position is not valued.
    then: float | None
    # What the player taken with it is worth today. None when he has no value today.
    now: float | None

    @property
    def change(self) -> float | None:
        """How far he rose above what his place was worth, or fell below it."""
        if self.then is None or self.now is None:
            return None
        return _rounded(self.now - self.then)


@dataclass(frozen=True)
class DraftWorths:
    """A draft's picks on draft day against today."""

    # By the pick's number in the whole draft.
    picks: Mapping[int, PickWorth]
    # Whether what a place was worth is a rookie pick's worth, and not today's player at the
    # same place at his position.
    rookie: bool = False
    # Whether the worth today counts the seasons after this one, and whether this season is
    # over, so that only they count.
    counts_later: bool = False
    ended: bool = False
    # As `Today` has it.
    unread_week: int | None = None


def _rookie_then(picks: Sequence[Pick], today: Today) -> dict[int, float]:
    """What each pick of a rookie draft was worth by its number."""
    numbers = sorted({pick.pick_no for pick in picks if not pick.keeper})
    worths = pick_worths(numbers, today.rates)
    return {number: _rounded(worths[number].later) for number in numbers if number in worths}


def _place_then(
    picks: Sequence[Pick], today: Today, rostered: Collection[str] = ()
) -> dict[int, float]:
    """What each pick's place at its position is worth today: the Nth player taken at a
    position is worth what the Nth most valuable one is now.

    A keeper was never on the board, so he takes no place and is left out of the players
    the places are set against: a kept star would otherwise push every pick at his position
    down one. So are the players in `rostered`, who were on a team as the draft began, but
    never a player the draft took.
    """
    taken = {pick.outcome.player_id for pick in picks if pick.outcome is not None}
    kept = {pick.outcome.player_id for pick in picks if pick.keeper and pick.outcome is not None}
    kept |= {player_id for player_id in rostered if player_id not in taken}
    places: dict[str, int] = defaultdict(int)
    found = {}
    for pick in sorted(picks, key=lambda pick: pick.pick_no):
        if pick.keeper or pick.outcome is None:
            continue
        position = pick.outcome.position
        ranked = today.ranked(position, kept)
        places[position] += 1
        if places[position] <= len(ranked):
            found[pick.pick_no] = ranked[places[position] - 1]
    return found


def by_rookie_worth(today: Today, *, rookie: bool) -> bool:
    """Whether a draft's places go by the rookie pick worth: a dynasty league's rookie draft,
    with the later seasons counted in full. Any other draft goes by today's players at the
    same place at each position."""
    return rookie and today.counts_later and bool(today.rates)


def draft_worths(
    picks: Sequence[Pick],
    today: Today,
    *,
    rookie: bool,
    rostered: Collection[str] = (),
) -> DraftWorths:
    """Every pick of a draft, by any team, on draft day against today.

    `rookie` says the draft is a dynasty league's rookie draft, whose picks are worth what
    rookies taken there go on to add. That needs the later seasons to count in full; where
    they do not, the place at the position stands in, as in any other draft. `rostered`
    holds the players already on a team as the draft began, in a league whose rosters
    carried over into it, who were not there to pick.
    """
    by_rookie = by_rookie_worth(today, rookie=rookie)
    then = _rookie_then(picks, today) if by_rookie else _place_then(picks, today, rostered)
    found = {}
    for pick in picks:
        worth = today.worth(pick.outcome.player_id) if pick.outcome is not None else None
        found[pick.pick_no] = PickWorth(
            then=None if pick.keeper else then.get(pick.pick_no),
            now=worth.total if worth is not None else None,
        )
    return DraftWorths(
        found,
        rookie=by_rookie,
        counts_later=today.counts_later,
        ended=today.ended,
        unread_week=today.unread_week,
    )


# Each league's worth today, by its league id, or why it has none, in words. A league that is
# not here is not looked at for its worth today.
LeagueWorths = Mapping[str, Today | str]
