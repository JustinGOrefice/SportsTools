"""The clock that the command line, the web service and its login read, and the zone of the
times they show."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

# US Eastern time, as `PENNSYLVANIA` in `promos/models.py` is, for the code that module is built
# on, such as the Sleeper client, which cannot import it from there.
EASTERN = ZoneInfo("America/New_York")


def current_time() -> datetime:
    """The time now, in UTC, where no hour is skipped or comes twice: a length of time added to
    it, such as a login's 30 days, is never an hour out.

    What is shown, and the day it is, are in Eastern time (`PENNSYLVANIA` in
    `promos/models.py`), which the command line and the service turn it into.
    """
    return datetime.now(UTC)
