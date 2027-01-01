"""How old the data behind the start/sit calls is, and when the injury statuses are too old.

The calls rest on inputs that are read again at different paces:

- The injury statuses come from Sleeper's player list, which Sleeper asks to be fetched at
  most once a day. They are held to a freshness limit, 24 hours unless it is set otherwise,
  and past it they are shown as out of date rather than as current.
- The projections are built from nflverse's past games and schedule, which are downloaded
  again after a day and built again after six hours. Past games are what the projections
  learn from. They say nothing about whether a player is active today, so they are not held
  to the status limit; their age is shown when it is more than an hour.
- Rosters, matchups and the lineups as they are set are read again within minutes, and on
  every `--refresh`, so their age is not shown.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sportstools.config import STATUS_MAX_AGE
from sportstools.promos.report import age, when

DEFAULT_STATUS_MAX_AGE = STATUS_MAX_AGE

# What each team's calls say when the injury statuses cannot be presented as current.
TEAM_WARNING = (
    "The injury statuses may be out of date, so each confidence assumes that every player "
    "shown as able to play does play."
)

# Projection data read more recently than this is as good as current, so its age is not shown.
PROJECTIONS_SHOWN_AFTER = timedelta(hours=1)


class StatusFreshness(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    # When the player list was fetched is not known.
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DataAge:
    """When each input of a start/sit report was read, as of the time the report ran."""

    # When the report ran. It carries the time zone the times are shown in.
    now: datetime
    # When Sleeper's player list, and so the injury statuses, was fetched.
    statuses_as_of: datetime | None
    # When the projections' dataset was built from nflverse's data.
    projections_as_of: datetime | None = None
    status_max_age: timedelta = DEFAULT_STATUS_MAX_AGE
    # Whether the player list was due to be fetched again and a new one could not be had, so an
    # older copy was used.
    statuses_refresh_failed: bool = False

    @property
    def status_age(self) -> timedelta | None:
        if self.statuses_as_of is None:
            return None
        return max(self.now - self.statuses_as_of, timedelta(0))

    @property
    def statuses(self) -> StatusFreshness:
        status_age = self.status_age
        if status_age is None:
            return StatusFreshness.UNKNOWN
        if status_age >= self.status_max_age:
            return StatusFreshness.STALE
        return StatusFreshness.CURRENT

    @property
    def statuses_uncertain(self) -> bool:
        """Whether the statuses cannot be presented as current: too old, of unknown age, or
        kept from before a fetch that failed."""
        return self.statuses is not StatusFreshness.CURRENT or self.statuses_refresh_failed

    @property
    def projections_age(self) -> timedelta | None:
        if self.projections_as_of is None:
            return None
        return max(self.now - self.projections_as_of, timedelta(0))


def limit(max_age: timedelta) -> str:
    """The freshness limit in words, as in "24-hour"."""
    return f"{max_age.total_seconds() / 3600:g}-hour"


def statuses_line(data: DataAge) -> str:
    """When the injury statuses were fetched, and whether they are current."""
    zone = data.now.tzinfo
    if data.statuses_as_of is None or data.status_age is None:
        return (
            "When Sleeper's player list was fetched is not known, so the injury statuses may "
            "be out of date. Check each player's status before kickoff."
        )
    fetched = f"{when(data.statuses_as_of, zone, data.now)}, {age(data.status_age)} ago"
    failed = (
        "Sleeper's player list could not be fetched again just now, so an older copy is used. "
        if data.statuses_refresh_failed
        else ""
    )
    if not data.statuses_uncertain:
        return (
            f"Injury statuses are current: Sleeper's player list was fetched {fetched}. "
            "Sleeper asks for it at most once a day."
        )
    if data.statuses is StatusFreshness.CURRENT:
        # Within the limit, but kept after a fetch that failed, so not shown as current.
        return (
            f"{failed}Injury statuses may be out of date: Sleeper's player list was fetched "
            f"{fetched}, within the {limit(data.status_max_age)} limit. Check each status "
            "before kickoff."
        )
    return (
        f"{failed}Injury statuses are out of date: Sleeper's player list was fetched "
        f"{fetched}, past the {limit(data.status_max_age)} limit. A player shown as able to "
        "play may have been ruled out since, and one listed as out may be back, so check "
        "each status before kickoff."
    )


def projections_line(data: DataAge) -> str | None:
    """When the projections' dataset was built. None when that is recent or not known."""
    projections_age = data.projections_age
    if (
        data.projections_as_of is None
        or projections_age is None
        or projections_age < PROJECTIONS_SHOWN_AFTER
    ):
        return None
    built = when(data.projections_as_of, data.now.tzinfo, data.now)
    return (
        f"Projections were built {built}, {age(projections_age)} ago, from nflverse's past "
        "games and schedule, which are downloaded again after a day. Past games say nothing "
        "about who is active today."
    )


def lines(data: DataAge) -> list[str]:
    """What a report says about the age of its data, the injury statuses first."""
    projections = projections_line(data)
    return [statuses_line(data), *([projections] if projections else [])]
