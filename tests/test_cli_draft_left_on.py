"""`sportstools draft --watch` left on for hours or days (#603): every hour, and after a kickoff,
the values are worked out from the start, so the watch shows what `draft` would if it were started
anew. Nothing here is real league data."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.draft.follow import ALL_OVER, NOT_FOUND, NOTHING_TO_FOLLOW
from sportstools.draft.report import NOBODY_LEFT
from sportstools.projections import outlook
from sportstools.projections.base import ProjectionSource
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.spread import backtest
from tests.draft.builders import (
    DRAFT_ID,
    RENEWED_DRAFT_ID,
    a_rookie,
    draft_json,
    pick_json,
    with_draft,
    with_rookie_draft,
)
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper, set_week
from tests.offseason import (
    DYNASTY,
    FIRST_GAME_2027,
    LEAGUES_2027,
    OFFSEASON,
    PRESEASON,
    REDRAFT,
    WEEK_1_2027,
    dynasty_sleeper,
    renew,
    says,
    season_dataset,
    with_2027,
)
from tests.test_cli_draft_kickoffs import (
    LOOK,
    OTHER_DRAFT_ID,
    SATURDAY,
    SUNDAY,
    WEEK,
    Look,
    Watched,
    drafting,
    each_read,
    other_draft,
    week_15,
)

MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)

PLAYERS = "/players/nfl"
ROSTERS = f"/league/{LEAGUE_ID}/rosters"


@pytest.fixture
def watched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Watched:
    return Watched(tmp_path, capsys, monkeypatch)


@pytest.fixture
def measured(monkeypatch: pytest.MonkeyPatch) -> list[datetime | None]:
    """The copy of nflverse's data, by when it was made, for each measure of how far past
    projections missed."""
    copies: list[datetime | None] = []

    def measure(source: ProjectionSource, dataset: Dataset, *rest: Any) -> Any:
        copies.append(dataset.fetched_at)
        return backtest(source, dataset, *rest)

    monkeypatch.setattr(outlook, "backtest", measure)
    return copies


def before_the_season(**catcher: Any) -> tuple[FakeSleeper, Dataset]:
    """The dynasty league's rookie draft, yet to begin, with Sore Catcher and a rookie the best
    still there. `catcher` is what Sleeper's player list says of the first."""
    fake = dynasty_sleeper(PRESEASON)
    with_rookie_draft(fake)
    a_rookie(fake)
    fake.routes[PLAYERS]["204"] |= {"injury_status": None} | catcher
    return fake, with_2027(season_dataset())


@pytest.mark.parametrize(
    ("news", "listed"),
    [
        ({"injury_status": "IR"}, "   2. Sore Catcher (WR, BUF) [IR]  "),
        ({"team": None}, "   2. Sore Catcher (WR) [Unsigned]  "),
    ],
)
def test_a_player_hurt_or_let_go_shows_once_the_player_list_is_a_day_old(
    watched: Watched, news: dict[str, object], listed: str
) -> None:
    """Nothing kicks off for a week, and nobody is picked."""
    fake, data = before_the_season()
    start = FIRST_GAME_2027 - 8 * DAY

    first, same_day, next_day, after, _ = watched(
        fake,
        data,
        *(start, start + 12 * HOUR, start + DAY, start + DAY + LOOK),
        doing={1: lambda: fake.routes[PLAYERS]["204"].update(news)},
    )

    assert "   1. Sore Catcher (WR, BUF)  " in first.printed
    assert same_day.printed == ""
    assert PLAYERS not in same_day.requests
    assert listed in next_day.printed
    assert next_day.requests.count(PLAYERS) == 1
    fresh = watched.fresh(fake)
    assert next_day.printed.strip() in fresh
    assert after == Look("", each_read(RENEWED_DRAFT_ID))


def test_an_injury_counts_from_21_days_before_the_season(watched: Watched) -> None:
    fake, data = before_the_season(injury_status="IR")
    near = FIRST_GAME_2027 - 21 * DAY

    first, before, counted, _ = watched(fake, data, near - 2 * DAY, near - 2 * LOOK, near + HOUR)

    assert "   1. Sore Catcher (WR, BUF) [IR]  " in first.printed
    assert before.printed == ""
    assert "   2. Sore Catcher (WR, BUF) [IR]  " in counted.printed
    fresh = watched.fresh(fake)
    assert counted.printed.strip() in fresh


def test_a_player_with_no_nfl_team_counts_nothing_once_the_season_has_begun(
    watched: Watched,
) -> None:
    fake, data = before_the_season(team=None)
    start = FIRST_GAME_2027 - 7 * DAY

    first, begun, _ = watched(
        fake, data, start, FIRST_GAME_2027, doing={1: lambda: says(fake, WEEK_1_2027)}
    )

    assert " Sore Catcher (WR) [Unsigned]  " in first.printed
    assert "Sore Catcher" not in begun.printed
    assert NOBODY_LEFT in begun.printed
    fresh = watched.fresh(fake)
    assert begun.printed.strip() in fresh


def test_the_weeks_after_the_one_it_was_started_in_go_as_they_are_played(watched: Watched) -> None:
    """With the statistics that come out meanwhile. Spare Back does far better in week 15."""
    fake, data = drafting(), season_dataset(played=14)
    monday = SUNDAY + DAY
    later = season_dataset(played=15)
    best = replace(later.logs["202"][-1], stats={"rush_yd": 150.0, "rec": 9.0, "rec_yd": 90.0})
    later = replace(later, logs={**later.logs, "202": [*later.logs["202"][:-1], best]})

    _, played, statistics, next_week, kickoff, _ = watched(
        fake,
        data,
        *(SUNDAY - HOUR, SUNDAY, monday, monday + 2 * DAY, SUNDAY + WEEK),
        doing={2: lambda: setattr(watched, "data", later), 3: lambda: set_week(fake, 16)},
    )

    # Every game of week 15 kicks off at once.
    assert "  Values for weeks 16 to 17, with 2 teams.\n  Every game of week 15 " in played.printed
    assert " Spare Back (RB, GB)                        17.0 " in played.printed
    assert " Spare Back (RB, GB)                        19.1 " in statistics.printed
    assert next_week.printed == ""
    assert "  Values for week 17, with 2 teams.\n  Every game of week 16 " in kickoff.printed
    fresh = watched.fresh(fake)
    assert kickoff.printed.strip() in fresh


def test_the_values_are_worked_out_again_every_hour_and_shown_if_a_figure_changed(
    watched: Watched,
) -> None:
    fake, data = drafting(), week_15()
    rosters = fake.routes[ROSTERS]
    times = [SATURDAY + minutes * MINUTE for minutes in (0, 59, 60, 61, 119, 120)]

    def trade() -> None:
        """The rival picks up Wire Wonder."""
        rosters[1]["players"] = ["201"]

    _, *looks, at, _ = watched(fake, data, *times, doing={5: trade})

    assert watched.reads == [times[0], times[2], times[5]]
    assert [look.printed for look in looks] == [""] * 4
    again = looks[1].requests
    assert [look.requests for look in looks] == [each_read(), again, each_read(), each_read()]
    assert again == [
        "/state/nfl",
        *[path for path in again if path.startswith("/user/")],
        *[path for path in again if path.startswith("/league/")],
        *each_read(),
    ]
    assert "Wire Wonder" not in at.printed
    fresh = watched.fresh(fake)
    assert at.printed.strip() in fresh


def test_a_change_that_no_figure_listed_shows_prints_nothing(watched: Watched) -> None:
    """A game of week 15 is moved by an hour, which the projections of those in it hold."""
    fake, data = drafting(), week_15()

    _, at, _ = watched(
        fake,
        data,
        *(SATURDAY, SATURDAY + HOUR),
        doing={1: lambda: setattr(watched, "data", week_15(DET=1))},
    )

    assert at.printed == ""


def test_a_computer_that_slept_works_the_values_out_once(watched: Watched) -> None:
    """Two rounds of kickoffs, a change of week and ten days of hours pass meanwhile."""
    fake, data = drafting(), season_dataset(played=14)
    awake = SATURDAY + 10 * DAY

    def sleep() -> None:
        set_week(fake, 17)
        watched.data = season_dataset(played=16)

    _, woken, *after, _ = watched(
        fake, data, SATURDAY, *(awake + look * LOOK for look in range(4)), doing={1: sleep}
    )

    assert watched.reads == [SATURDAY, awake]
    assert "  Values for week 17, with 2 teams.\n" in woken.printed
    fresh = watched.fresh(fake)
    assert woken.printed.strip() in fresh
    assert after == [Look("", each_read())] * 3


def test_a_failed_read_is_said_once_and_tried_again_every_five_minutes(watched: Watched) -> None:
    fake, data = drafting(), week_15()
    rosters, picks = fake.routes[ROSTERS], fake.routes[f"/draft/{DRAFT_ID}/picks"]
    hour = SATURDAY + HOUR

    def gone() -> None:
        del fake.routes[ROSTERS]

    _, failed, picked, tried, soon, again, after, _ = watched(
        fake,
        data,
        *(SATURDAY, hour, hour + LOOK, hour + 5 * MINUTE, hour + 9 * MINUTE, hour + 10 * MINUTE),
        hour + 11 * MINUTE,
        doing={
            1: gone,
            2: lambda: picks.append(pick_json(2, "201", 1)),
            4: lambda: fake.routes.update({ROSTERS: rosters}),
        },
    )

    assert failed.printed == (
        "The values are still those from Sat Dec 19, 1:00 PM EST: what new ones need could not "
        f"be read from Sleeper (Sleeper has nothing at {ROSTERS}). Trying again every 5 minutes.\n"
    )
    assert picked.printed.startswith("\nSynthetic League (2026): ")
    assert "2 of 6 picks made" in picked.printed
    assert picked.requests == each_read()
    assert tried.printed == ""
    assert ROSTERS in tried.requests
    assert soon == Look("", each_read())
    assert ROSTERS in again.requests
    assert again.printed == "The values are up to date again.\n"
    assert after == Look("", each_read())


def test_a_later_failure_is_said_with_the_time_of_the_values_there_are_then(
    watched: Watched,
) -> None:
    fake, data = drafting(), week_15()
    rosters = fake.routes[ROSTERS]
    hour = SATURDAY + HOUR

    def gone() -> None:
        del fake.routes[ROSTERS]

    _, _, again, next_hour, failed, _ = watched(
        fake,
        data,
        *(SATURDAY, hour, hour + 5 * MINUTE, hour + 65 * MINUTE, hour + 125 * MINUTE),
        doing={1: gone, 2: lambda: fake.routes.update({ROSTERS: rosters}), 4: gone},
    )

    assert again.printed == "The values are up to date again.\n"
    assert ROSTERS in next_hour.requests
    assert next_hour.printed == ""
    assert failed.printed.startswith("The values are still those from Sat Dec 19, 3:05 PM EST: ")


def test_nflverse_s_failed_read_keeps_the_values_too(
    watched: Watched, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, data = drafting(), week_15()

    def fail(*_: object) -> Dataset:
        raise NflverseError("Could not load the nflverse data: no network")

    _, failed, _ = watched(
        fake,
        data,
        *(SATURDAY, SATURDAY + HOUR),
        doing={1: lambda: monkeypatch.setattr(cli, "load_dataset", fail)},
    )

    assert failed.printed.endswith(
        " nflverse (Could not load the nflverse data: no network). Trying again every 5 minutes.\n"
    )


def test_values_worked_out_while_the_draft_cannot_be_read_show_once_it_can(
    watched: Watched,
) -> None:
    """They are not worked out a second time for it."""
    fake, data = drafting(), week_15(KC=3)
    path = f"/draft/{DRAFT_ID}"
    listed = fake.routes[path]

    def gone() -> None:
        del fake.routes[path]

    _, failed, at, _ = watched(
        fake,
        data,
        *(SUNDAY - HOUR, SUNDAY, SUNDAY + LOOK),
        doing={1: gone, 2: lambda: fake.routes.update({path: listed})},
    )

    assert failed.printed == (
        f"Sleeper could not be read just now (Sleeper has nothing at {path}). Trying again.\n"
    )
    assert "  Week 15 counts only for players whose game has not kicked off. " in at.printed
    assert at.requests == each_read()


def test_it_goes_on_with_what_it_was_asked_for(watched: Watched) -> None:
    """One league, one player listed, one later season and the season named."""
    fake, data = before_the_season()
    renew(fake, redraft=True)
    with_rookie_draft(fake)
    other = draft_json(draft_id=OTHER_DRAFT_ID, league_id=OTHER_LEAGUE_ID)
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = [other]
    asked = ["--league", "everlasting", "--season", "2027", "--top", "1", "--seasons", "1"]
    start = FIRST_GAME_2027 - 8 * DAY

    first, next_day, _ = watched(
        fake,
        data,
        *(start, start + DAY),
        doing={1: lambda: fake.routes[PLAYERS]["204"].update(injury_status="IR")},
        argv=asked,
    )

    assert "   1. Sore Catcher (WR, BUF)  " in first.printed
    assert "and the season after it, with 2 teams." in next_day.printed
    assert "   1. New Face (WR, KC) [rookie, NFL pick 5]  " in next_day.printed
    assert "   2. " not in next_day.printed
    assert REDRAFT not in next_day.printed
    fresh = watched.fresh(fake, *asked)
    assert next_day.printed.strip() in fresh


def test_a_draft_or_a_league_that_comes_later_is_not_followed(watched: Watched) -> None:
    """The draft it was started for ends, and its league begins another."""
    fake, data = dynasty_sleeper({"season_type": "regular", "week": 15}), week_15()
    with_draft(fake)
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = []
    later = draft_json(draft_id=OTHER_DRAFT_ID)

    def more() -> None:
        fake.routes[f"/league/{LEAGUE_ID}/drafts"].append(later)
        other_draft(fake, OTHER_LEAGUE_ID)

    _, hour, over = watched(
        fake,
        data,
        *(SATURDAY, SATURDAY + HOUR, SATURDAY + 2 * HOUR),
        doing={1: more, 2: lambda: fake.routes[f"/draft/{DRAFT_ID}"].update(status="complete")},
    )

    assert hour.printed == ""
    assert hour.requests[-3:] == each_read()
    assert f"/draft/{OTHER_DRAFT_ID}" not in hour.requests
    assert "): over, 0 of 6 picks made." in over.printed
    assert over.printed.endswith(f"{ALL_OVER}\n")


def test_a_league_that_draft_finds_no_more_is_left_with_the_reason(watched: Watched) -> None:
    """The dynasty league is renewed for 2027, and `draft` looks in the new one from then on."""
    fake, data = dynasty_sleeper(PRESEASON), with_2027(season_dataset())
    with_draft(fake, season="2027")
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = []
    start = FIRST_GAME_2027 - 8 * DAY

    _, gone = watched(fake, data, start, start + HOUR, doing={1: lambda: renew(fake)})

    assert gone.printed == (
        f"\n{DYNASTY} (2026): Synthetic Squad\n  {NOT_FOUND}\n{NOTHING_TO_FOLLOW}\n"
    )


def test_it_ends_as_draft_does_once_there_is_no_week_to_look_at(watched: Watched) -> None:
    """A computer sleeps from week 15 until after the season, whose reason goes to stderr. The
    league is no dynasty league, whose draft would go on."""
    fake, data = drafting(), season_dataset(played=14)
    fake.routes[LEAGUES_2027] = []

    _, ended = watched(
        fake,
        data,
        *(SATURDAY, SATURDAY + 60 * DAY),
        doing={1: lambda: says(fake, OFFSEASON)},
        code=1,
    )

    assert ended.printed == ""


def test_what_past_projections_missed_is_measured_again_only_with_new_statistics(
    watched: Watched, measured: list[datetime | None]
) -> None:
    """It takes most of the time that the values do, in which no pick is read."""
    built = SATURDAY - HOUR
    fake, data = drafting(), replace(week_15(), fetched_at=built)
    counts: list[int] = []
    later = replace(data, fetched_at=built + 6 * HOUR)

    def note() -> None:
        counts.append(len(measured))

    def new() -> None:
        note()
        watched.data = later

    hours = [SATURDAY + hours * HOUR for hours in range(4)]
    watched(fake, data, *hours, doing={1: note, 2: new, 3: note})

    assert counts[0] == counts[1] > 0
    assert counts[2] == len(measured) == 2 * counts[0]


def test_the_leagues_of_each_season_keep_that_season_s_measures(
    watched: Watched, measured: list[datetime | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One league drafts for 2027. The other, not renewed yet, is read from 2026's statistics."""
    fake, data = dynasty_sleeper(PRESEASON), with_2027(season_dataset())
    renew(fake, redraft=True)
    fake.routes[LEAGUES_2027].pop(0)
    (redraft,) = fake.routes[LEAGUES_2027]
    other_draft(fake, redraft["league_id"])
    with_draft(fake, season="2027")
    start = FIRST_GAME_2027 - 8 * DAY
    copies = {year: replace(data, fetched_at=start - year * MINUTE) for year in (2026, 2027)}
    first: list[datetime | None] = []
    monkeypatch.setattr(cli, "load_dataset", lambda seasons, *_: copies[seasons[-1]])

    watched(fake, data, start, start + HOUR, doing={1: lambda: first.extend(measured)})

    assert set(first) == {found.fetched_at for found in copies.values()}
    assert measured == first


def test_a_player_new_to_the_list_is_named_when_he_is_picked(watched: Watched) -> None:
    """A kicker in a league that starts none, who has no value."""
    fake, data = before_the_season()
    picks = fake.routes[f"/draft/{RENEWED_DRAFT_ID}/picks"]
    start = FIRST_GAME_2027 - 8 * DAY

    _, _, picked, moved, _ = watched(
        fake,
        data,
        *(start, start + DAY, start + DAY + LOOK, start + 2 * DAY),
        doing={
            1: lambda: a_rookie(fake, "399", full_name="Ann Sample", position="K"),
            2: lambda: picks.append(pick_json(1, "399", 1)),
            3: lambda: fake.routes[PLAYERS]["399"].update(team="DET"),
        },
    )

    assert "1.01 Ann Sample (K, KC)" in picked.printed
    assert "1.01 Ann Sample (K, DET)" in moved.printed
