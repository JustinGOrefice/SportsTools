from datetime import UTC, datetime

from sportstools.clock import current_time


def test_the_clock_is_in_utc() -> None:
    # A length of time added to it is then never an hour out, as it is across a clock change
    # in a zone that has one.
    before = datetime.now(UTC)
    now = current_time()
    after = datetime.now(UTC)

    assert now.tzinfo is UTC
    assert before <= now <= after
