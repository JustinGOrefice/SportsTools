from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sportstools import weekly
from sportstools.projections.models import Placement, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.outlook import Projector
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import League, NflState, Player, User
from sportstools.weekly import (
    LAST_WEEK,
    PastWeek,
    ReadSchedule,
    ReviewWeek,
    Week,
    WeekNow,
    between,
    first_week,
    is_dynasty,
    no_leagues_yet,
    not_under_way,
    offseason,
    renewals,
    returning,
    review_week,
    season_ages,
    week_now,
    week_over,
)
from tests.fakes import (
    LEAGUE_ID,
    OTHER_LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    game,
    league_json,
    standard_dataset,
)
from tests.offseason import (
    LEAGUES_2026,
    LEAGUES_2027,
    RENEWED_ID,
    WEEK_17,
    WEEK_18,
    dynasty_sleeper,
    renew,
)

THIS_WEEK = WeekNow(2026, 15)
NO_WEEK_LEFT = "the 2026 regular season is over, so there is no week left to look at."


def state(
    season_type: str = "regular", week: int = 15, *, season: str = "2026", leagues: str = ""
) -> NflState:
    """What Sleeper says of the calendar. `leagues` is the season of its leagues, which is
    the NFL's own unless it is given."""
    return NflState(
        season=season, season_type=season_type, week=week, league_season=leagues or season
    )


def schedules(*seasons: int, played: int = 0) -> ReadSchedule:
    """Schedules of 18 weeks for these seasons and no other, the first `played` weeks of each
    with results."""
    games = [
        game(week, "KC", "DAL", season=season, played=week <= played)
        for season in seasons
        for week in range(1, 19)
    ]
    return lambda season: Schedule([item for item in games if item.season == season])


def unread(season: int) -> Schedule:
    raise NflverseError(f"Could not load nflverse's schedule: {season}")


@pytest.mark.parametrize("week", range(1, 19))
@pytest.mark.parametrize("leagues", ["2026", "2027"])
def test_a_week_of_the_regular_season_is_sleeper_s_and_reads_no_schedule(
    week: int, leagues: str
) -> None:
    """Week 18 too, and also when Sleeper's leagues have moved on to 2027 by then. Sleeper is
    taken to say regular with such a week only from the season's week 1 until it leaves week
    18, so the schedule is not read to check it."""
    assert week_now(state("regular", week, leagues=leagues), unread) == WeekNow(2026, week)


@pytest.mark.parametrize(
    ("season_type", "week"),
    [
        *((kind, week) for kind in ("post", "off") for week in (0, 1, 18, 19, 22)),
        # A week past the season's last, or none, while Sleeper still calls it the season.
        ("regular", 19),
        ("regular", 0),
    ],
)
def test_after_week_18_the_season_is_over_whatever_week_sleeper_gives(
    season_type: str, week: int
) -> None:
    assert week_now(state(season_type, week), schedules(2026, played=18)) == PastWeek(
        2026, None, NO_WEEK_LEFT
    )


def test_in_the_postseason_the_schedule_is_not_read() -> None:
    """Sleeper is taken to say post only while the season it gives is the one just played."""
    assert week_now(state("post", 1), unread) == PastWeek(2026, None, NO_WEEK_LEFT)


@pytest.mark.parametrize("season_type", ["off", "offseason", "OFF", ""])
def test_a_season_type_sleeper_does_not_document_is_read_through_the_schedule(
    season_type: str,
) -> None:
    """Its documentation lists only pre, regular and post, so whatever word it uses between
    seasons gets the same answers."""
    over = week_now(state(season_type, 0), schedules(2026, played=18))
    ahead = week_now(state(season_type, 0, leagues="2027"), schedules(2026, 2027))

    assert over == PastWeek(2026, None, NO_WEEK_LEFT)
    assert ahead == WeekNow(2027, 1, ahead=True)
    with pytest.raises(NflverseError):
        week_now(state(season_type, 0), unread)


@pytest.mark.parametrize("season_type", ["post", "off"])
@pytest.mark.parametrize("week", [0, 1, 19])
def test_once_the_leagues_are_next_season_s_the_season_over_is_still_the_last_one_played(
    season_type: str, week: int
) -> None:
    found = week_now(state(season_type, week, leagues="2027"), schedules(2026, played=18))

    assert found == PastWeek(
        2026,
        None,
        "the 2026 regular season is over, and there is no week to look at until the 2027 "
        "schedule is out.",
    )
    assert found.review == "`sportstools review --season 2026` grades the lineups you set in it."


def test_the_season_is_over_even_when_the_next_schedule_cannot_be_read() -> None:
    assert week_now(state("off", 0, leagues="2027"), unread) == PastWeek(
        2026,
        None,
        "the 2026 regular season is over, and the 2027 schedule cannot be read now, so there "
        "is no week to look at.",
    )


@pytest.mark.parametrize("week", [0, 1, 19])
def test_once_the_next_schedule_is_out_its_week_1_is_looked_at(week: int) -> None:
    both = schedules(2026, 2027)

    assert week_now(state("off", week, leagues="2027"), both) == WeekNow(2027, 1, ahead=True)


@pytest.mark.parametrize("week", [0, 1, 2, 4])
def test_the_preseason_s_week_is_not_one_of_the_season(week: int) -> None:
    """Sleeper's week may count the preseason's own weeks, which it does not document, so
    its week 2 in the preseason is not taken as the season's. Nor is the schedule read:
    Sleeper is taken to say pre only while the season has its schedule out and has yet to
    begin."""
    assert week_now(state("pre", week), unread) == WeekNow(2026, 1, ahead=True)


def test_a_season_sleeper_has_moved_on_to_early_is_not_over() -> None:
    """Whether Sleeper's own season moves on before the preseason is not documented."""
    moved_on = state("off", 0, season="2027")

    found = week_now(moved_on, schedules(2026, played=18))
    assert isinstance(found, PastWeek)
    assert found.season == 2026
    assert week_now(moved_on, schedules(2026, 2027)) == WeekNow(2027, 1, ahead=True)
    # The results of the season before, in the same schedule, do not end it.
    whole = [*schedules(2026, played=18)(2026).games, *schedules(2027)(2027).games]
    assert week_now(moved_on, lambda _: Schedule(whole)) == WeekNow(2027, 1, ahead=True)
    # Its first game has been played, and Sleeper says what it said before it.
    assert week_now(moved_on, schedules(2027, played=1)) == WeekNow(2027, 1, ahead=True)
    assert week_now(moved_on, schedules(2027, played=18)) == PastWeek(
        2027, None, "the 2027 regular season is over, so there is no week left to look at."
    )


def test_a_schedule_that_has_to_be_read_and_cannot_be_is_an_error() -> None:
    with pytest.raises(NflverseError):
        week_now(state("off", 0), unread)


@pytest.mark.parametrize("week", [15, 16, 18])
def test_this_week_and_the_later_ones_are_not_over(week: int) -> None:
    assert week_over(THIS_WEEK, 2026, week) is None


def test_an_earlier_week_is_over_and_the_review_grades_it() -> None:
    over = week_over(THIS_WEEK, 2026, 14)

    assert over is not None
    assert (over.season, over.week) == (2026, 14)
    assert over.reason == (
        "week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 and "
        "later can be looked at."
    )
    # The command line says how to look back at it. A page links to its review instead.
    assert over.review == "`sportstools review --week 14` grades the lineup you set in week 14."


def test_every_week_of_an_earlier_season_is_over() -> None:
    expected = PastWeek(
        2025,
        None,
        "the 2025 season is over. Each lineup is read as it is set now, so only this season "
        "can be looked at.",
    )

    assert week_over(THIS_WEEK, 2025, 15) == expected
    assert week_over(THIS_WEEK, 2025, 18) == expected
    assert expected.review == (
        "`sportstools review --season 2025` grades the lineups you set in it."
    )


@pytest.mark.parametrize("week", [1, 17, 19])
def test_no_week_of_a_season_that_is_over_can_be_asked_for(week: int) -> None:
    over = PastWeek(2026, None, NO_WEEK_LEFT)

    assert week_over(over, 2026, week) == over
    assert week_over(over, 2025, week) == PastWeek(
        2025,
        None,
        "the 2025 season is over. Each lineup is read as it is set now, so a season that is "
        "over cannot be looked at.",
    )


def test_before_a_season_begins_only_it_can_be_looked_at() -> None:
    now = WeekNow(2027, 1, ahead=True)

    assert week_over(now, 2027, 1) is None
    assert week_over(now, 2027, 5) is None
    assert week_over(now, 2026, 18) == PastWeek(
        2026,
        None,
        "the 2026 season is over. Each lineup is read as it is set now, so only the 2027 "
        "season can be looked at.",
    )


@pytest.mark.parametrize("now", [THIS_WEEK, PastWeek(2026, None, NO_WEEK_LEFT)])
def test_a_later_season_is_not_over_and_starts_at_week_1(now: WeekNow | PastWeek) -> None:
    assert week_over(now, 2027, 1) is None
    assert first_week(now, 2027) == 1
    assert first_week(THIS_WEEK, 2026) == 15


def test_a_user_with_no_leagues_yet_looks_back_only_before_the_season_begins() -> None:
    user = User(user_id="1", display_name="Test Manager")

    assert no_leagues_yet(WeekNow(2027, 1, ahead=True), user) == PastWeek(
        2026, None, "the 2026 season is over, and Test Manager has no NFL leagues in 2027 yet."
    )
    assert no_leagues_yet(WeekNow(2027, 1), user) is None


def test_ages_are_taken_as_the_season_started_from_the_birth_date() -> None:
    """The age curves are indexed by the age on 1 September, so a birthday since then
    does not move a player on a year, as Sleeper's age today does."""
    players = {
        "1": Player(player_id="1", age=30, birth_date="1996-10-01"),
        "2": Player(player_id="2", age=30, birth_date="1996-08-01"),
        "3": Player(player_id="3", age=24, birth_date=""),
        "4": Player(player_id="4", age=None, birth_date=None),
    }

    assert season_ages(players, 2026) == {"1": 29, "2": 30, "3": 24}


def test_an_age_too_young_to_be_right_is_left_out() -> None:
    players = {
        "1": Player(player_id="1", age=None, birth_date="2026-01-01"),
        "2": Player(player_id="2", age=-3, birth_date=None),
        "3": Player(player_id="3", age=None, birth_date="2008-08-31"),
    }

    assert season_ages(players, 2026) == {"3": 18}


def test_free_agents_on_injured_reserve_this_season_get_their_return(
    sleeper: FakeSleeper,
) -> None:
    # SEA plays every week but 15, through week 18.
    schedule = Schedule(
        [game(week, "SEA", "NYJ") for week in range(1, 19) if week != 15]
        + [game(week, "MIA", "BUF") for week in range(1, 19)]
    )
    dataset = replace(
        standard_dataset(),
        schedule=schedule,
        reserve={
            # Hurt Runner (SEA), listed IR, went on injured reserve in week 11.
            "107": Placement(2026, 11),
            # On injured reserve last season: nothing to say about this one.
            "106": Placement(2025, 11),
            # Not listed IR by Sleeper, whatever the rosters say.
            "103": Placement(2026, 11),
            # Without an NFL team, so without games to come back for.
            "110": Placement(2026, 11),
        },
    )
    with sleeper.client() as client:
        user, _, _ = fetch_leagues(client, "test_manager")
        players = client.players()
        for player_id in ("106", "110"):
            players[player_id] = players[player_id].model_copy(update={"injury_status": "IR"})
        context = Week(
            client, user, Projector(dataset), players, 2026, 15, datetime(2026, 12, 18, tzinfo=UTC)
        )

        found = returning(context, ["107", "106", "103", "110", "108", "999"])

    assert list(found) == ["107"]
    # SEA's games in weeks 11 to 14 are the four he misses.
    assert (found["107"].placed, found["107"].earliest) == (11, 16)
    assert found["107"].chances[16] == pytest.approx(0.19)


@pytest.mark.parametrize(
    ("now", "found"),
    [
        (WeekNow(2026, 1), False),
        (WeekNow(2026, 18), False),
        (PastWeek(2026, None, "over"), True),
        (WeekNow(2027, 1, ahead=True), True),
    ],
)
def test_between_seasons_is_from_the_last_week_to_the_next_season_s_first(
    now: WeekNow | PastWeek, found: bool
) -> None:
    assert between(now) is found


@pytest.mark.parametrize(("kind", "found"), [(None, False), (0, False), (1, False), (2, True)])
def test_only_a_dynasty_league_s_rosters_carry_over_whole(kind: int | None, found: bool) -> None:
    league = League.model_validate(league_json(settings={"type": kind}))

    assert is_dynasty(league) is found


AFTER_2026 = PastWeek(2026, None, "over")
BEFORE_2027 = WeekNow(2027, 1, ahead=True)


def between_seasons(
    fake: FakeSleeper, now: WeekNow | PastWeek
) -> tuple[int, list[str], list[str], list[str]]:
    """The season that is over, and the ids of the leagues ahead, kept and over."""
    with fake.client() as client:
        found = offseason(client, User(user_id=USER_ID, username="u", display_name="U"), now)
    assert found.past is (now if isinstance(now, PastWeek) else None)
    ahead, kept, over = (
        [league.league_id for league in leagues]
        for leagues in (found.ahead, found.kept, found.over)
    )
    return found.season, ahead, kept, over


def test_after_a_season_its_dynasty_leagues_go_on_and_the_others_are_over() -> None:
    found = between_seasons(dynasty_sleeper(), AFTER_2026)

    assert found == (2026, [], [LEAGUE_ID], [OTHER_LEAGUE_ID])


def test_a_renewed_dynasty_league_is_the_new_one_and_the_old_one_is_left_out() -> None:
    fake = dynasty_sleeper()
    renew(fake, redraft=True)

    found = between_seasons(fake, AFTER_2026)

    # The league of one season has nothing to count in its new season yet.
    assert found == (2026, [], [RENEWED_ID], [OTHER_LEAGUE_ID])


def test_a_dynasty_league_that_starts_next_season_is_among_them() -> None:
    fake = dynasty_sleeper()
    settings = fake.routes[LEAGUES_2026][0]["settings"]
    fake.routes[LEAGUES_2027] = [league_json(league_id="77", season="2027", settings=settings)]

    _, _, kept, _ = between_seasons(fake, AFTER_2026)

    assert kept == ["77", LEAGUE_ID]


def test_once_the_next_season_has_a_week_1_only_a_league_not_renewed_is_without_one() -> None:
    fake = dynasty_sleeper()
    before = between_seasons(fake, BEFORE_2027)
    renew(fake)
    after = between_seasons(fake, BEFORE_2027)

    # Nothing is left to say of the league of one season by then.
    assert before == (2026, [], [LEAGUE_ID], [])
    assert after == (2026, [RENEWED_ID], [], [])


def renewed_ids(calendar: Mapping[str, Any], *, over: bool = False) -> tuple[list[str], bool]:
    """The ids of the leagues `renewals` gives in 2026 at a point of the calendar, the dynasty
    league renewed for 2027, and whether the 2027 leagues were read."""
    fake = dynasty_sleeper(calendar)
    renew(fake)
    with fake.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager", "2026")
        context = Week(
            client,
            user,
            Projector(standard_dataset()),
            client.players(),
            2026,
            calendar["week"],
            datetime(2026, 12, 30, tzinfo=UTC),
            over=over,
        )
        found = renewals(context, fetch_lineups(client, user, leagues))
    return [entry.league.league_id for entry in found], LEAGUES_2027 in fake.requests


def test_once_its_championship_is_over_a_renewed_league_is_read_in_place_of_its_last() -> None:
    """In week 18, after the dynasty league's last playoff week. The other league is not a
    dynasty league, so it is not looked for."""
    assert renewed_ids(WEEK_18) == ([RENEWED_ID, OTHER_LEAGUE_ID], True)


def test_while_a_championship_is_on_the_next_season_s_leagues_are_not_read() -> None:
    assert renewed_ids(WEEK_17) == ([LEAGUE_ID, OTHER_LEAGUE_ID], False)


def test_once_the_regular_season_is_over_the_leagues_are_left_as_they_are() -> None:
    """`offseason` has read each as the renewed league already."""
    assert renewed_ids(WEEK_18, over=True) == ([LEAGUE_ID, OTHER_LEAGUE_ID], False)


def test_a_player_with_no_nfl_team_counts_in_a_renewed_league_in_its_last_week() -> None:
    """Week 17 is the renewed league's last playoff week, as it was the league's before."""
    fake = dynasty_sleeper(WEEK_17)
    renew(fake)
    with fake.client() as client:
        user, _, (renewed,) = fetch_leagues(client, "test_manager", "2027")
        context = Week(
            client,
            user,
            Projector(standard_dataset()),
            client.players(),
            2026,
            17,
            datetime(2026, 12, 30, tzinfo=UTC),
        )

        assert weekly._counts_unsigned(context, renewed)


def test_a_review_of_the_season_under_way_reads_the_worth_today_from_this_week() -> None:
    assert review_week(THIS_WEEK, 2026) == ReviewWeek(15)
    assert review_week(THIS_WEEK, 2025) == not_under_way(2025)


def test_a_review_of_the_season_just_over_reads_it_from_the_last_week() -> None:
    over = PastWeek(2026, None, NO_WEEK_LEFT)
    ahead = WeekNow(2027, 1, ahead=True)

    assert review_week(over, 2026) == ReviewWeek(LAST_WEEK, over=True)
    assert review_week(ahead, 2026) == ReviewWeek(LAST_WEEK, over=True)
    assert review_week(over, 2025) == not_under_way(2025)
    assert review_week(ahead, 2027) == not_under_way(2027)
    assert not_under_way(2025) == (
        "The 2025 season is not the one under way, so what its players and picks are worth "
        "today is not shown."
    )
