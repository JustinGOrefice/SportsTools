"""Made-up players and teams for the lineup tests. Nothing here is real league data."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sportstools.lineup.advice import Advice, advise
from sportstools.projections.base import LineBasis
from sportstools.projections.lines import ANYTIME_TD, RECEIVING_YARDS, RECEPTIONS
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup

KICKOFF = datetime(2026, 12, 20, 18, tzinfo=UTC)
BEFORE = KICKOFF - timedelta(days=2)
AFTER = KICKOFF + timedelta(minutes=1)

Starters = Sequence[tuple[str, PlayerOutlook | None]]


def player(name: str, position: str | None, points: float | None, **fields: Any) -> PlayerOutlook:
    """A made-up player whose id is his name, projected from ten games with a spread of 5."""
    values: dict[str, Any] = {
        "team": "KC",
        "spread": None if points is None else 5.0,
        "kickoff": KICKOFF,
        "games": 10,
    }
    return PlayerOutlook(name, name, position, points=points, **(values | fields))


# When made-up week-1 lines were read: Tuesday 15 December 2026, 10:00 AM Eastern.
LINES_READ = datetime(2026, 12, 15, 15, tzinfo=UTC)
# What a made-up projection from betting lines rests on: a receiver's catches and yards
# from two books, and his touchdowns from three.
LINES = LineBasis(
    read_at=(LINES_READ,),
    oldest_line=LINES_READ,
    books=(
        (RECEPTIONS, ("book a", "book b")),
        (RECEIVING_YARDS, ("book a", "book b")),
        (ANYTIME_TD, ("book a", "book b", "book c")),
    ),
    filled=("passing", "rushing"),
    touchdowns="price",
)
LINES_REASON = (
    "Projected from betting lines read Tue Dec 15, 10:00 AM EST, because the projections have "
    "no game of his from this season or last: his catches and receiving yards from 2 books, "
    "his touchdowns from 3 books. Neither this way of projecting nor its ± range has been "
    "checked on past seasons."
)


def lined(name: str, position: str | None, points: float | None, **fields: Any) -> PlayerOutlook:
    """A made-up player projected from betting lines, with no past game behind it."""
    return player(name, position, points, **({"games": 0, "lines": LINES} | fields))


def team_lineup(
    starters: Starters, bench: Sequence[PlayerOutlook] = (), team_name: str = "Synthetic Squad"
) -> TeamLineup:
    def listed(item: PlayerOutlook) -> LineupPlayer:
        return LineupPlayer(item.player_id, item.name, item.position, item.team, item.injury_status)

    return TeamLineup(
        team_name=team_name,
        wins=0,
        losses=0,
        ties=0,
        starters=tuple(LineupSlot(slot, listed(item) if item else None) for slot, item in starters),
        bench=tuple(listed(item) for item in bench),
        reserve=(),
        taxi=(),
    )


def recommend(
    starters: Starters,
    bench: Sequence[PlayerOutlook] = (),
    now: datetime = BEFORE,
    *,
    stale_statuses: bool = False,
) -> Advice:
    everyone = [*(item for _, item in starters if item is not None), *bench]
    outlooks = {item.player_id: item for item in everyone}
    return advise(team_lineup(starters, bench), outlooks, now, stale_statuses=stale_statuses)
