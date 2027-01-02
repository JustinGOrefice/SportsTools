"""Which rookie pick a trade names, from how it is typed.

A pick is named by its draft and its round, and by the team it began with where that is needed:

    2027 1st            its round, also typed "2027 1st round" or "2027 round 1"
    2027 1st from TEAM  the one that began with a team, named whole or in part
    2027 1.03           the 3rd pick of round 1

Case does not matter, and nor does an accent in a team's name. "pick" may follow the round.
Without a team, a name is the team's own pick of the round where it still has it, as
`RookiePick.name` shows that pick. A pick to get with no player beside it is looked for among
every other team's picks, where a name without a team fits each of the round's. The web app
sends a pick's id instead (`RookiePick.pick_id`), which works here too.

No player can be meant by any of these. No player's name begins with four digits and a space,
and Sleeper's player ids have no space in them, so whatever begins with a season and a space is
read as a pick, or refused as one. A pick's id begins with "pick-" and a season.

"2027 1.03" also says where the owner expects a pick to fall. Once the order of the draft is
set it names the pick that has that place, and no other. Until then it names the team's pick in
that round, which then counts what the 3rd pick is worth and not the round's average. Where only
some places are known, a pick known to have the place goes before one whose place is not.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from sportstools.odds.names import name_holds
from sportstools.trades.analysis import TradeError
from sportstools.values.picks import LeaguePicks, RookiePick

# A pick's id, and what else is read as one: whatever begins with a season and a space.
_ID = re.compile(r"\s*pick-(?P<season>\d{4})-(?P<round>\d+)-(?P<first_owner>\d+)\s*")
_SEASON_FIRST = re.compile(r"\s*\d{4}\s+\S")

_TYPED = re.compile(
    r"""\s*(?P<season>\d{4})\s+
    (?:
        (?P<numbered>\d{1,2})\.(?P<place>\d{1,2})
        | (?P<ordinal>\d{1,2})(?:st|nd|rd|th)(?:\s+round)?
        | round\s+(?P<round>\d{1,2})
    )
    (?:\s+pick)?
    (?:\s+from\s+(?P<team>\S.*?))?\s*""",
    re.IGNORECASE | re.VERBOSE,
)

_FORMS = '"2027 1st", "2027 round 1" or "2027 1.03", with "from" and a team\'s name after it'


@dataclass(frozen=True)
class Giver:
    """The picks one side of a trade can give, and how a message names the side."""

    picks: Sequence[RookiePick]
    # Where they were looked for: "on your team".
    where: str
    # What a message that lists them says first: "Your picks". None when the other team is not
    # known yet, so that the picks are those of every other team: too many to list, and not one
    # team's, so that none of them is the side's own.
    whose: str | None


@dataclass(frozen=True)
class _Typed:
    """A pick as it was typed."""

    season: int
    round: int
    place: int | None = None
    # The team it began with: a part of its name, in lower case, or its roster's number.
    team: str | None = None
    first_owner: int | None = None


def names_pick(wanted: str) -> bool:
    """Whether what was typed for a trade is a pick and not a player."""
    return bool(_ID.fullmatch(wanted) or _SEASON_FIRST.match(wanted))


def _read(wanted: str) -> _Typed:
    known = _ID.fullmatch(wanted)
    if known is not None:
        season, round_number, owner = (int(part) for part in known.groups())
        return _Typed(season, round_number, first_owner=owner)
    found = _TYPED.fullmatch(wanted)
    if found is None:
        raise TradeError(f"{wanted!r} is not a pick as a trade names one: {_FORMS}.")
    team = found["team"]
    number = found["numbered"] or found["ordinal"] or found["round"]
    return _Typed(
        int(found["season"]),
        int(number),
        int(found["place"]) if found["place"] else None,
        team.casefold() if team else None,
    )


def _matches(typed: _Typed, picks: Sequence[RookiePick]) -> list[RookiePick]:
    """The picks among `picks` that were meant, by the draft, the round and what else was
    typed. A team's whole name goes before a part of one, and a name written just so before one
    that is so but for accents."""
    found = [
        pick
        for pick in picks
        if (pick.season, pick.round) == (typed.season, typed.round)
        and (typed.place is None or pick.place in {None, typed.place})
        and (typed.first_owner is None or pick.first_owner == typed.first_owner)
    ]
    if typed.team is None:
        return found
    whole = [pick for pick in found if pick.team.casefold() == typed.team]
    written = whole or [pick for pick in found if typed.team in pick.team.casefold()]
    if written:
        return written
    near = [pick for pick in found if name_holds(pick.team, typed.team)]
    # Two names that hold each other are the same.
    return [pick for pick in near if name_holds(typed.team, pick.team)] or near


def _meant(typed: _Typed, giver: Giver) -> list[RookiePick]:
    """The side's picks that were meant. A pick known to have the place typed goes before one
    whose place is not known. With no team typed, a team's own pick of the round is meant where
    the team still has it, as `RookiePick.name` shows it, and any other is named with its team.
    Every other team's picks are not one team's, so none of them is meant that way."""
    found = _matches(typed, giver.picks)
    placed = [pick for pick in found if typed.place is not None and pick.place == typed.place]
    if placed:
        return placed
    own = [pick for pick in found if pick.is_own]
    if typed.team is None and giver.whose is not None and len(own) == 1:
        return own
    return found


def find_pick(wanted: str, giver: Giver, league: LeaguePicks) -> RookiePick:
    """The one pick that `wanted` names among those a side of the trade can give.

    `league` holds every team's picks. Raises `TradeError` when it names none of the side's
    picks or more than one, with the picks there are.
    """
    typed = _read(wanted)
    if typed.place is not None and not 1 <= typed.place <= league.teams:
        raise TradeError(
            f"{wanted!r} is not a pick here: a round has {league.teams} picks, one for each team."
        )
    found = _meant(typed, giver)
    if len(found) > 1:
        raise TradeError(_several(wanted, found, giver))
    if not found:
        raise TradeError(_none(wanted, typed, giver, league))
    (pick,) = found
    if typed.place is None or pick.place is not None:
        return pick
    # The place the owner expects, in place of an order that is not set.
    return replace(pick, place=typed.place, expected=True)


def _several(wanted: str, found: Sequence[RookiePick], giver: Giver) -> str:
    """That more than one pick was meant, with each as it can be typed. Two teams of the same
    name can only be told apart by the pick's id."""
    listed = [pick.full_name for pick in found]
    how = "Give the team it began with too."
    if len(set(listed)) < len(listed):
        listed = [f"{pick.full_name} ({pick.pick_id})" for pick in found]
        how = "Give the pick's id, in brackets here."
    return f"{wanted!r} matches more than one pick {giver.where}: {'; '.join(listed)}. {how}"


def _none(wanted: str, typed: _Typed, giver: Giver, league: LeaguePicks) -> str:
    """Why a pick named is not among a side's: who has it, when only one can be meant, and the
    picks the side has."""
    said = [f"No pick {giver.where} matches {wanted!r}."]
    elsewhere = _matches(typed, league.picks)
    if len(elsewhere) == 1 and (holder := league.names.get(elsewhere[0].holder)) is not None:
        said.append(f"{holder} has the {elsewhere[0].name}.")
    if giver.whose is not None:
        listed = "; ".join(pick.name for pick in giver.picks) or "none"
        said.append(f"{giver.whose}: {listed}.")
    return " ".join((*said, *league.missing))
