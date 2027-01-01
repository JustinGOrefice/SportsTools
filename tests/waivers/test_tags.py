"""When a one-week injury tag in Sleeper's player list still covers the week a pickup is for."""

from collections.abc import Collection
from datetime import UTC, datetime, tzinfo

import pytest

from sportstools.clock import EASTERN
from sportstools.lineup.alerts import GameWeek
from sportstools.projections.models import Game, Schedule
from sportstools.sleeper.lineup import LineupPlayer
from sportstools.waivers.tags import lapsed, tags_from
from tests.fakes import game


def at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    """A time in Eastern in the made-up season."""
    return datetime(2026, month, day, hour, minute, tzinfo=EASTERN)


def two_games(week: int, thursday: datetime, monday: datetime, *, bye: bool = False) -> list[Game]:
    """A week with KC's game on Thursday and MIA's on Monday night. SEA plays on Thursday too,
    unless it has a bye."""
    games = [
        game(week, "KC", "DAL", kickoff=thursday),
        game(week, "MIA", "BUF", kickoff=monday),
    ]
    return games if bye else [*games, game(week, "SEA", "NYJ", kickoff=thursday)]


# Weeks 5 to 7, from Thursday 8 October, with SEA's bye in week 6.
SCHEDULE = Schedule(
    [
        *two_games(5, at(10, 8, 20, 15), at(10, 12, 20, 15)),
        *two_games(6, at(10, 15, 20, 15), at(10, 19, 20, 15), bye=True),
        *two_games(7, at(10, 22, 20, 15), at(10, 26, 20, 15)),
    ]
)
SUNDAY, TUESDAY, WEDNESDAY = at(10, 11, 11, 40), at(10, 13, 11, 40), at(10, 14, 11, 40)


def tagged(status: str | None = "Out", team: str | None = "KC") -> LineupPlayer:
    return LineupPlayer("1", "Hurt", "WR", team, status)


def gone(  # noqa: PLR0913 - the optional arguments are named
    week: int,
    now: datetime,
    fetched: datetime | None,
    player: LineupPlayer | None = None,
    *,
    played: bool = False,
    idle: Collection[int] = (),
) -> bool:
    """Whether the player's tag is not one for `week`, or for the next one once it is over, or for
    a pickup who has `played` in it, past the `idle` weeks, which count nothing."""
    games = GameWeek(SCHEDULE, 2026, week, now)
    found = lapsed([player or tagged()], games, fetched, played=played, idle=idle)
    return found == {"1"}


@pytest.mark.parametrize(
    ("first", "expected"),
    [
        (at(10, 15, 20, 15), at(10, 14, 9)),
        # A season that opens on a Wednesday, and a last week that starts on a Saturday.
        (at(9, 9, 20, 20), at(9, 9, 9)),
        (at(12, 26, 16, 30), at(12, 23, 9)),
        # The clocks go back on 1 November, between the Wednesday and the Sunday.
        (at(11, 1, 13), at(10, 28, 9)),
        # A Tuesday night's kickoff, which is Wednesday in UTC.
        (datetime(2026, 10, 14, 0, 15, tzinfo=UTC), at(10, 7, 9)),
    ],
)
def test_a_week_s_tags_are_its_own_from_wednesday_morning(
    first: datetime, expected: datetime
) -> None:
    later = game(3, "MIA", "BUF", kickoff=first.astimezone(UTC).replace(year=2027))
    schedule = Schedule([later, game(3, "KC", "DAL", kickoff=first)])

    found = tags_from(schedule, 2026, 3)

    assert found == expected


def test_a_week_with_no_kickoff_known_has_no_such_time() -> None:
    schedule = Schedule([game(3, "KC", "DAL")])

    found = tags_from(schedule, 2026, 3)

    assert found is None


@pytest.mark.parametrize("zone", [EASTERN, UTC], ids=["Eastern", "UTC"])
@pytest.mark.parametrize(
    ("fetched", "expected"),
    [
        (SUNDAY, True),
        (at(10, 12, 23, 59), True),
        (TUESDAY, True),
        # 8 PM and 11:59 PM on Tuesday in Eastern are Wednesday in UTC.
        (at(10, 13, 20), True),
        (at(10, 13, 23, 59), True),
        (at(10, 14, 0), True),
        (at(10, 14, 8, 59), True),
        (at(10, 14, 9), False),
        (WEDNESDAY, False),
        (at(10, 15, 19), False),
    ],
    ids=lambda value: f"{value:%a %H:%M}" if isinstance(value, datetime) else "",
)
@pytest.mark.parametrize("status", ["Out", "Doubtful", "out"])
def test_last_week_s_tag_does_not_count_until_a_list_fetched_on_wednesday_has_it(
    fetched: datetime, expected: bool, status: str, zone: tzinfo
) -> None:
    """Sleeper's week has moved on to week 6. The server's own time zone changes nothing."""
    now = max(fetched, TUESDAY).astimezone(zone)

    found = gone(6, now, fetched.astimezone(zone), tagged(status))

    assert found is expected


def test_an_old_list_s_tag_does_not_count_once_wednesday_has_come() -> None:
    """The list is over a day old, as `refresh --watch` leaves it on a Tuesday or a Wednesday."""
    found = [gone(6, now, TUESDAY) for now in (WEDNESDAY, at(10, 15, 10))]

    assert found == [True, True]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (SUNDAY, False),
        # During Monday night's game, and once it has been on for as long as a game lasts.
        (at(10, 12, 23, 44), False),
        (at(10, 12, 23, 45), True),
        (TUESDAY, True),
    ],
)
def test_a_tag_counts_until_its_week_s_games_are_over(now: datetime, expected: bool) -> None:
    """Sleeper's week is still week 5, whose games decide it and not Sleeper."""
    found = gone(5, now, SUNDAY)

    assert found is expected


def test_a_player_whose_team_has_a_bye_keeps_last_week_s_tag() -> None:
    idle = tagged(team="SEA")

    # Whether Sleeper's week has moved on to week 6 or not.
    at_the_bye = [gone(week, TUESDAY, SUNDAY, idle) for week in (5, 6)]
    in_the_bye = gone(6, at(10, 16, 12), WEDNESDAY, idle)
    after_it = [gone(7, now, now, idle) for now in (at(10, 20, 11, 40), at(10, 21, 11, 40))]

    assert at_the_bye == [False, False]
    assert not in_the_bye
    # The tag goes on the Wednesday after the bye, unless he is listed again.
    assert after_it == [True, False]


def test_a_tag_says_nothing_of_a_later_week_asked_for() -> None:
    """In week 5 it covers week 6 for a player who has a bye then, and week 7 for nobody."""
    playing = [gone(week, SUNDAY, SUNDAY) for week in (5, 6, 7)]
    idle = [gone(week, SUNDAY, SUNDAY, tagged(team="SEA")) for week in (5, 6, 7)]

    assert playing == [False, True, True]
    assert idle == [False, False, True]


def test_a_tag_does_not_cover_the_week_after_for_a_pickup_who_has_played() -> None:
    """He can be claimed only after it. A player whose team has a bye then keeps his tag."""
    monday = at(10, 12, 18)
    idle = tagged(team="SEA")

    yet_to_play = [gone(5, monday, SUNDAY, each) for each in (tagged(), idle)]
    played = [gone(5, monday, SUNDAY, each, played=True) for each in (tagged(), idle)]
    # The last week has none after it.
    last = gone(7, at(10, 26, 18), at(10, 25, 12), played=True)

    assert yet_to_play == [False, False]
    assert played == [True, False]
    assert last


def test_a_tag_has_to_cover_a_week_that_counts_for_the_team() -> None:
    """In week 5 it covers week 6 for a player who has a bye then, and week 7 for nobody."""
    seattle = tagged(team="SEA")
    weeks: list[tuple[int, ...]] = [(), (5,), (5, 6), (6,), (5, 6, 7)]

    playing = [gone(5, SUNDAY, SUNDAY, idle=idle) for idle in weeks]
    resting = [gone(5, SUNDAY, SUNDAY, seattle, idle=idle) for idle in weeks]
    # A pickup who has played, or any on the Tuesday after the games, is for the week after,
    # and past it where that one counts nothing.
    played = [gone(5, SUNDAY, SUNDAY, seattle, played=True, idle=idle) for idle in weeks]
    over = [gone(5, TUESDAY, SUNDAY, seattle, idle=idle) for idle in weeks]

    assert playing == [False, True, True, False, True]
    assert resting == [False, False, True, False, True]
    assert played == [False, False, True, True, True]
    assert over == played


def test_once_the_week_is_over_it_is_the_next_one_for_every_pickup() -> None:
    """On Wednesday, with Sleeper's own week still the one before."""
    found = [gone(5, WEDNESDAY, WEDNESDAY, played=each) for each in (False, True)]

    assert found == [False, False]


@pytest.mark.parametrize("status", ["IR", "PUP", "Sus", "DNR", "NA", "Questionable", None])
def test_no_other_status_is_held_to_a_week(status: str | None) -> None:
    found = [gone(6, TUESDAY, SUNDAY, tagged(status), played=each) for each in (False, True)]

    assert found == [False, False]


def test_a_tag_does_not_count_where_nothing_shows_the_week_it_is_for() -> None:
    no_time = gone(6, TUESDAY, None)
    # Before the season's first week, and once its last is over.
    before = gone(5, at(9, 1, 12), at(9, 1, 11))
    after = gone(7, at(10, 27, 12), at(10, 26, 12))
    # A player with no team has no bye to keep it through.
    teamless = gone(6, TUESDAY, SUNDAY, tagged(team=None))
    # Nor has a team with no game in any week before the list was fetched.
    unknown = gone(5, at(9, 1, 12), at(9, 1, 11), tagged(team="LV"))

    assert (no_time, before, after, teamless, unknown) == (True, True, True, True, True)
