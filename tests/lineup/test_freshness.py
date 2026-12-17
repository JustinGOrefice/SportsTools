from datetime import UTC, datetime, timedelta

import pytest

from sportstools.lineup.freshness import (
    DataAge,
    StatusFreshness,
    limit,
    lines,
    projections_line,
    statuses_line,
)

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


def ages(
    statuses_age: timedelta | None,
    *,
    projections_as_of: datetime | None = None,
    status_max_age: timedelta = timedelta(hours=24),
    statuses_refresh_failed: bool = False,
) -> DataAge:
    """The ages of a report run at NOW, whose statuses were fetched `statuses_age` before."""
    return DataAge(
        NOW,
        None if statuses_age is None else NOW - statuses_age,
        projections_as_of,
        status_max_age,
        statuses_refresh_failed,
    )


def test_statuses_fetched_shortly_before_the_report_are_current() -> None:
    data = ages(timedelta(minutes=5))

    assert data.statuses is StatusFreshness.CURRENT
    assert not data.statuses_uncertain
    assert statuses_line(data) == (
        "Injury statuses are current: Sleeper's player list was fetched Fri Dec 18, 11:55 AM "
        "UTC, 5 min ago. Sleeper asks for it at most once a day."
    )


def test_cached_statuses_show_their_true_age() -> None:
    data = ages(timedelta(hours=23, minutes=59))

    assert data.statuses is StatusFreshness.CURRENT
    assert "fetched Thu Dec 17, 12:01 PM UTC, 23 h 59 min ago" in statuses_line(data)


@pytest.mark.parametrize("old", [timedelta(hours=24), timedelta(days=3, hours=2)])
def test_statuses_past_24_hours_are_out_of_date(old: timedelta) -> None:
    data = ages(old)

    assert data.statuses is StatusFreshness.STALE
    assert data.statuses_uncertain
    line = statuses_line(data)
    assert line.startswith("Injury statuses are out of date: Sleeper's player list was fetched ")
    assert "past the 24-hour limit" in line
    # An old Out is not presented as certain, nor an old clean bill as active.
    assert "one listed as out may be back" in line
    assert "may have been ruled out since" in line


def test_the_limit_can_be_set() -> None:
    data = ages(timedelta(hours=7), status_max_age=timedelta(hours=6))

    assert data.statuses is StatusFreshness.STALE
    assert "past the 6-hour limit" in statuses_line(data)
    assert limit(timedelta(hours=1.5)) == "1.5-hour"


def test_statuses_of_unknown_age_are_not_presented_as_current() -> None:
    data = ages(None)

    assert data.statuses is StatusFreshness.UNKNOWN
    assert data.statuses_uncertain
    assert statuses_line(data) == (
        "When Sleeper's player list was fetched is not known, so the injury statuses may be "
        "out of date. Check each player's status before kickoff."
    )


def test_a_failed_refresh_is_said_and_never_shown_as_current() -> None:
    data = ages(timedelta(hours=30), statuses_refresh_failed=True)

    assert statuses_line(data).startswith(
        "Sleeper's player list could not be fetched again just now, so an older copy is used. "
        "Injury statuses are out of date:"
    )

    # Under a looser limit the copy is within it, and the failure is still said.
    looser = ages(timedelta(hours=30), statuses_refresh_failed=True, status_max_age=timedelta(2))
    assert looser.statuses is StatusFreshness.CURRENT
    assert looser.statuses_uncertain
    assert statuses_line(looser) == (
        "Sleeper's player list could not be fetched again just now, so an older copy is used. "
        "Injury statuses may be out of date: Sleeper's player list was fetched Thu Dec 17, "
        "6:00 AM UTC, 1 d 6 h ago, within the 48-hour limit. Check each status before "
        "kickoff."
    )
    assert "are current" not in statuses_line(looser)
    assert "are current" not in statuses_line(data)


def test_a_fetch_time_after_the_report_counts_as_just_now() -> None:
    data = DataAge(NOW, NOW + timedelta(minutes=1))

    assert data.status_age == timedelta(0)
    assert "under a minute ago" in statuses_line(data)


def test_the_projections_age_is_shown_only_when_it_differs_meaningfully() -> None:
    recent = ages(timedelta(hours=1), projections_as_of=NOW - timedelta(minutes=59))
    older = ages(timedelta(hours=1), projections_as_of=NOW - timedelta(hours=5, minutes=30))

    assert projections_line(recent) is None
    assert projections_line(ages(timedelta(hours=1))) is None
    assert projections_line(older) == (
        "Projections were built Fri Dec 18, 6:30 AM UTC, 5 h 30 min ago, from nflverse's "
        "past games and schedule, which are downloaded again after a day. Past games say "
        "nothing about who is active today."
    )
    assert lines(recent) == [statuses_line(recent)]
    assert lines(older) == [statuses_line(older), projections_line(older)]


def test_old_projection_data_does_not_make_the_statuses_out_of_date() -> None:
    data = ages(timedelta(hours=1), projections_as_of=NOW - timedelta(days=3))

    assert data.statuses is StatusFreshness.CURRENT
    assert not data.statuses_uncertain
