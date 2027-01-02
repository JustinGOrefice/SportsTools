"""Which game and which side something typed in names, among the games the odds provider lists.

A bet typed in names its game by part of a team's name, and its side the same way. What logs
a bet reads both here, and so does what checks a price before it is bet.
"""

from collections.abc import Collection, Sequence
from datetime import date, datetime

from sportstools.bets.log import BetLogError
from sportstools.bets.models import TEAM_MARKETS
from sportstools.odds.consensus import family
from sportstools.odds.models import MONEYLINE, SPREADS, TOTALS, Event
from sportstools.odds.names import name_holds
from sportstools.promos.models import PENNSYLVANIA

_TOTAL_SIDES = {"over": "Over", "under": "Under"}


def _named(typed: str, teams: Collection[str]) -> list[str]:
    """Those of `teams` whose name holds what was typed, or else that hold it but for accents."""
    written = [team for team in teams if typed.casefold() in team.casefold()]
    return written or [team for team in teams if name_holds(team, typed)]


def team_games(events: Sequence[Event], team: str, otherwise: str) -> list[Event]:
    """The listed games of the one team whose name holds `team`. `otherwise` closes the
    refusal when no game has one: what to look at again, or to do in its place."""
    teams = _named(team, sorted({name for event in events for name in teams_of(event)}))
    if not teams:
        raise BetLogError(f"no listed game has a team called {team}. {otherwise}")
    if len(teams) > 1:
        raise BetLogError(f"{team} fits more than one team: {', '.join(teams)}. Say which.")
    return [event for event in events if teams[0] in teams_of(event)]


def day_of(moment: datetime) -> date:
    """The day of a kickoff as the owner sees it, in Eastern time."""
    return moment.astimezone(PENNSYLVANIA).date()


def games_on(games: Sequence[Event], kickoff: datetime) -> list[Event]:
    """The games on the day of `kickoff`, which can be that day alone, without a time.

    Two teams can play twice in a day, as baseball's can. A game that starts at that very time is
    then the one meant.
    """
    that_day = [event for event in games if day_of(event.kickoff) == day_of(kickoff)]
    return [event for event in that_day if event.kickoff == kickoff] or that_day


def game_text(event: Event) -> str:
    return f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"


def teams_of(event: Event | None) -> list[str]:
    """The teams of a game looked up, the away team first as its name has them: none for a
    game in the owner's own words."""
    if event is None:
        return []
    return [name for name in (event.away_team, event.home_team) if name]


def side_of(market: str, typed: str, teams: Sequence[str]) -> str:
    """The side as the odds provider names it, so a closing price can be matched to it.

    Only a moneyline and a spread, main or alternate, have a team as the side: one of
    `teams`, the game's. A prop, a parlay or any other market keeps the owner's own words,
    with a game looked up or without.
    """
    on_a_team = market in TEAM_MARKETS
    if on_a_team and family(market) == TOTALS and typed.casefold() in _TOTAL_SIDES:
        return _TOTAL_SIDES[typed.casefold()]
    if not teams or not on_a_team or family(market) not in (MONEYLINE, SPREADS):
        return typed
    matches = _named(typed, teams)
    if len(matches) != 1:
        raise BetLogError(
            f"{typed} does not pick one side of {' at '.join(teams)}. Name one of the teams."
        )
    return matches[0]
