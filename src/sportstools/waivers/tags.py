"""Whether an injury status that covers one week still covers the week a pickup is for.

Sleeper takes back the tag of a player listed Out once the NFL week he was ruled out for is over.
Its help page "Injury Statuses and IR Eligibility", read on 2026-12-31, says that his status
"will revert to its previous designation early Wednesday morning" unless he has been ruled out
for his next game too, and that he keeps the tag through a bye that comes next. So on a Tuesday
the player list still has last week's tags, and a player moved to reserve by one of them is soon
there without the right to be, with the team's roster locked. That can be before the week's waiver
claims run, which in some leagues is early on Wednesday too: which comes first is not known.

The page says the same of suspended, questionable and doubtful for a bye, but not on which day any
of those goes. Doubtful is read as Out is, since the tool takes both to cover one week
(`SHORT_TERM`), though the page also says that a player listed Out can go back to doubtful. When
a suspended tag goes, or one of DNR or NA, is not known, so none of those is held to a week.

A pickup who has played this week has to wait longer than one who has not. Sleeper's help page
"Waivers for Regular Season & Playoffs" says that a player is locked at his kickoff and stays on
waivers until the league's clear day, in its example after midnight on Wednesday in Pacific time.
So for him a tag counts only when it covers the week after this one, the first he can play in.
Another of its pages, "After Game Waivers & Custom Daily Waivers", says that a league can turn that
off, and can have waivers on other days. The league is taken to do neither.

Where this week counts nothing for the team, as on its bye in the league's playoffs, every pickup
is for the first week that does, so for room on reserve a tag has to cover that one.

The rule here is Claude's choice, and rests on when the player list was fetched: Sleeper's own
week may move on before or after its tags do, and that has not been measured.
"""

from collections.abc import Iterable
from datetime import datetime, time, timedelta

from sportstools.clock import EASTERN
from sportstools.lineup.alerts import GameWeek
from sportstools.projections.models import Schedule
from sportstools.projections.outlook import SHORT_TERM
from sportstools.sleeper.lineup import LineupPlayer

# The day last week's tags go, Monday being 0, and the time in Eastern they are taken to be gone
# by. Sleeper says "early Wednesday morning" without an hour or a time zone: this is 6 AM in
# Pacific time.
WEDNESDAY = 2
TAGS_GONE = time(9)


def tags_from(schedule: Schedule, season: int, week: int) -> datetime | None:
    """When the tags in Sleeper's player list are first those of `week`: once last week's have
    gone, on the last Wednesday up to its first game. None when no kickoff of it is known."""
    kickoffs = [
        game.kickoff
        for game in schedule.games
        if game.season == season and game.week == week and game.kickoff is not None
    ]
    if not kickoffs:
        return None
    first = min(kickoffs).astimezone(EASTERN).date()
    wednesday = first - timedelta(days=(first.weekday() - WEDNESDAY) % 7)
    return datetime.combine(wednesday, TAGS_GONE, EASTERN)


def lapsed(
    players: Iterable[LineupPlayer],
    games: GameWeek,
    fetched: datetime | None,
    *,
    played: bool = False,
    since: int | None = None,
) -> frozenset[str]:
    """The ids of the players whose one-week status is not one for the week a pickup is for, so
    that by then it is gone.

    That week is the one `games` looks at, or the first after it once its games are all over, or
    for a pickup who has `played` in it, whose own game has kicked off. It is never before `since`,
    the first week that counts for the team, where one is given.
    `fetched` is when the player list was, and a tag is of the week whose tags the list had then
    (`tags_from`). A tag of an earlier week still counts for a player whose team has had no game
    since that week, as on a bye. Without a time, or a week left, no such tag counts.
    """
    season = {game.week for game in games.schedule.games if game.season == games.season}
    first = max(games.week + 1 if played else games.week, since or 0)
    coming = min(
        (week for week in season if week >= first and not games.played(week)), default=None
    )
    return frozenset(
        player.player_id
        for player in players
        if (player.injury_status or "").casefold() in SHORT_TERM
        and (coming is None or fetched is None or not _covers(player.team, coming, games, fetched))
    )


def _covers(team: str | None, week: int, games: GameWeek, fetched: datetime) -> bool:
    """Whether a one-week tag in a player list fetched at `fetched` covers `week` for a player of
    `team`."""
    while week > 0:
        start = tags_from(games.schedule, games.season, week)
        if start is not None and fetched >= start:
            return True
        if team is None or games.schedule.game_for(games.season, week, team) is not None:
            return False
        # His team has a bye, so he keeps the tag he had the week before.
        week -= 1
    return False
