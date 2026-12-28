"""The clock that the command line, the web service and its login read."""

from datetime import UTC, datetime


def current_time() -> datetime:
    """The time now, in UTC, where no hour is skipped or comes twice: a length of time added to
    it, such as a login's 30 days, is never an hour out.

    What is shown, and the day it is, are in Eastern time (`PENNSYLVANIA` in
    `promos/models.py`), which the command line and the service turn it into.
    """
    return datetime.now(UTC)
