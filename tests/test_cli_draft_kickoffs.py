"""`sportstools draft --watch` while the week's games kick off (#589): the values are worked out
again once one has, since a player who has played counts for the weeks after it alone (#576).
Nothing here is real league data."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.draft.follow import ALL_OVER, NOTHING_TO_FOLLOW
from sportstools.draft.report import FORECAST_LINE
from sportstools.lineup.playoffs import Out
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Dataset, Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.cache import MemoryCache
from sportstools.values.report import nothing_left
from tests.draft.builders import (
    DRAFT_ID,
    RENEWED_DRAFT_ID,
    THURSDAY,
    draft_json,
    first_weekend,
    past_first_weekend,
    past_seasons,
    pick_json,
    with_draft,
    with_rookie_draft,
)
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper, clock_at, game, set_week
from tests.offseason import (
    DYNASTY,
    FIRST_GAME,
    FIRST_GAME_2027,
    LEAGUES_2027,
    PRESEASON,
    REDRAFT,
    WEEK_17,
    WEEK_18,
    dynasty_sleeper,
    renew,
    season_dataset,
    with_2027,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper

# When every game of week 15 kicks off, unless a test moves one.
SUNDAY = datetime(2026, 12, 20, 18, tzinfo=UTC)
SATURDAY = SUNDAY - timedelta(days=1)
LOOK = timedelta(seconds=30)
WEEK = timedelta(weeks=1)
OTHER_DRAFT_ID = "900000000000000010"

LEAGUE = f"/league/{LEAGUE_ID}"


def each_read(draft_id: str = DRAFT_ID) -> list[str]:
    """What a look at a draft asks of Sleeper."""
    return [f"/draft/{draft_id}", f"/draft/{draft_id}/picks", f"/draft/{draft_id}/traded_picks"]


def week_15(*more: Game, **hours: float) -> Dataset:
    """The waiver tests' past, with a game of week 15 moved by the hours given for its home team,
    and any `more` games."""
    data = waiver_dataset()
    games = [
        replace(found, kickoff=found.kickoff + timedelta(hours=hours.get(found.home, 0)))
        if found.week == 15 and found.kickoff is not None
        else found
        for found in data.schedule.games
    ]
    return replace(data, schedule=Schedule([*games, *more]))


@dataclass(frozen=True)
class Look:
    """What the watch printed at a look, and asked of Sleeper."""

    printed: str
    requests: list[str]


class Watched:
    """Runs `draft --watch` on a clock that each wait moves to the next look."""

    def __init__(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self.settings = Settings(
            sleeper_username="test_manager",
            cache_dir=tmp_path / "cache",
            projection_source=BASELINE,
        )
        self.capsys = capsys
        self.now = SATURDAY
        self.pause: Callable[[], object] = lambda: None
        monkeypatch.setattr(cli, "current_time", lambda: self.now)
        monkeypatch.setattr(cli, "pause", lambda _: self.pause())
        monkeypatch.setattr(cli, "load_past_seasons", lambda season, *_: past_seasons(season))

    def __call__(
        self,
        fake: FakeSleeper,
        data: Dataset,
        *times: datetime,
        doing: Mapping[int, Callable[[], object]] | None = None,
    ) -> list[Look]:
        """What is printed and asked at the start, at the first of `times`, at a look at each of
        the others, and as the watch ends. `doing` has what happens just before a look, by its
        number. After the last look the watch is stopped with Ctrl+C."""
        found: list[Look] = []

        def note() -> None:
            found.append(Look(self.capsys.readouterr().out, fake.requests.copy()))
            fake.requests.clear()

        def pause() -> None:
            note()
            if len(found) == len(times):
                raise KeyboardInterrupt
            self.now = times[len(found)]
            (doing or {}).get(len(found), lambda: None)()

        def clock() -> float:
            return self.now.timestamp()

        self.now, self.pause = times[0], pause
        client = fake.client(cache=MemoryCache(clock=clock), clock=clock)
        code = self._run(client, data, "--watch")
        assert code == 0
        note()
        return found

    def fresh(self, fake: FakeSleeper, data: Dataset) -> str:
        """What `draft` prints at the time it is now, started anew."""
        code = self._run(fake.client(clock=clock_at(self.now)), data)
        assert code == 0
        return self.capsys.readouterr().out

    def _run(self, client: Any, data: Dataset, *argv: str) -> int:
        return main(["draft", *argv], settings=self.settings, client=client, dataset=data)


@pytest.fixture
def watched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Watched:
    return Watched(tmp_path, capsys, monkeypatch)


def drafting() -> FakeSleeper:
    fake = waiver_sleeper()
    with_draft(fake, pick_json(1, "204", 2))
    return fake


def other_draft(fake: FakeSleeper, league_id: str) -> None:
    """Give another league a draft under way."""
    draft = draft_json(draft_id=OTHER_DRAFT_ID, league_id=league_id)
    path = f"/draft/{OTHER_DRAFT_ID}"
    fake.routes |= {
        f"/league/{league_id}/drafts": [draft],
        path: draft,
        f"{path}/picks": [],
        f"{path}/traded_picks": [],
    }


def test_a_kickoff_shows_the_draft_again_with_the_values_from_then_on(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3, MIA=3)

    start, before, at, after, _ = watched(
        fake, data, SATURDAY, SUNDAY - LOOK, SUNDAY, SUNDAY + LOOK
    )

    # Wire Wonder plays at 18:00 UTC.
    assert "   1. Wire Wonder (WR, DET)                      37.0   +26.7   2 wk    +7.4\n" in (
        start.printed
    )
    assert (before.printed, after.printed) == ("", "")
    assert "\n  Values for weeks 15 to 17, with 2 teams.\n  Week 15 counts only for " in at.printed
    assert " Wire Wonder (WR, DET)                      18.5 " in at.printed
    fresh = watched.fresh(fake, data)
    assert at.printed.strip() in fresh


def test_each_kickoff_counts_and_the_last_leaves_the_weeks_after(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3, MIA=6)
    # An auction is named each time, and not followed.
    fake.routes[f"{LEAGUE}/drafts"].append(draft_json(draft_id=OTHER_DRAFT_ID, type="auction"))
    times = [SUNDAY + timedelta(hours=hours) for hours in (-1, 0, 3, 6, 7)]

    _, first, second, last, after, _ = watched(fake, data, *times)

    for look in (first, second):
        assert "  Values for weeks 15 to 17, with 2 teams.\n" in look.printed
        assert "  Not followed: the 2026 auction draft, " in look.printed
    assert "  Values for weeks 16 to 17, with 2 teams.\n  Every game of week 15 " in last.printed
    assert after.printed == ""


def test_a_kickoff_that_moves_no_figure_shown_waits_for_the_next_pick(watched: Watched) -> None:
    """Nobody in the league plays in it."""
    fake, data = drafting(), week_15(game(15, "LAR", "ARI", kickoff=SATURDAY))
    begun = "Week 15 counts only for players whose game has not kicked off."
    picks = fake.routes[f"/draft/{DRAFT_ID}/picks"]

    start, at, picked, _ = watched(
        fake,
        data,
        SATURDAY - LOOK,
        SATURDAY,
        SATURDAY + LOOK,
        doing={2: lambda: picks.append(pick_json(2, "201", 1))},
    )

    assert begun not in start.printed
    assert at.printed == ""
    assert begun in picked.printed


def test_sleeper_is_asked_for_more_only_at_a_kickoff(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3)
    times = [SUNDAY + timedelta(minutes=minutes) for minutes in (-180, -90, -1, 0, 1, 60, 180)]

    _, *looks, _ = watched(fake, data, *times)

    again = [f"{LEAGUE}/rosters", f"{LEAGUE}/users"]
    assert [look.requests for look in looks] == [
        each_read(),
        each_read(),
        [*again, *each_read()],
        each_read(),
        each_read(),
        [*again, *each_read()],
    ]


def test_a_failed_read_at_a_kickoff_is_said_and_tried_at_the_next_look(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3)

    def fail() -> None:
        fake.failures.extend([httpx.ConnectError("no network")] * 4)

    _, failed, at, _ = watched(
        fake, data, SUNDAY - timedelta(hours=1), SUNDAY, SUNDAY + LOOK, doing={1: fail}
    )

    assert failed.printed.startswith("Sleeper could not be read just now (")
    assert failed.printed.endswith("before the last kickoff. Trying again.\n")
    assert "  Week 15 counts only for players whose game has not kicked off. " in at.printed


def test_picks_still_show_while_the_values_cannot_be_worked_out_again(watched: Watched) -> None:
    """The draft itself can be read. Its rosters, which the values need, cannot."""
    fake, data = drafting(), week_15(KC=3)
    path = f"{LEAGUE}/rosters"
    rosters, picks = fake.routes[path], fake.routes[f"/draft/{DRAFT_ID}/picks"]
    begun = "  Week 15 counts only for players whose game has not kicked off. "

    def gone() -> None:
        del fake.routes[path]

    _, failed, picked, at, _ = watched(
        fake,
        data,
        *(SUNDAY - timedelta(hours=1), SUNDAY, SUNDAY + LOOK, SUNDAY + 2 * LOOK),
        doing={
            1: gone,
            2: lambda: picks.append(pick_json(2, "201", 1)),
            3: lambda: fake.routes.update({path: rosters}),
        },
    )

    said = (
        f"Sleeper could not be read just now (Sleeper has nothing at {path}), so the values are "
        "those from before the last kickoff. Trying again.\n"
    )
    assert failed.printed == said
    assert picked.printed.startswith(f"{said}\nSynthetic League (2026): ")
    assert "2 of 6 picks made" in picked.printed
    assert begun not in picked.printed
    assert begun in at.printed
    fresh = watched.fresh(fake, data)
    assert at.printed.strip() in fresh


def test_a_look_at_which_nothing_can_be_read_says_so_once(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3)

    def fail() -> None:
        fake.failures.extend([httpx.ConnectError("no network")] * 8)

    _, failed, at, _ = watched(
        fake, data, SUNDAY - timedelta(hours=1), SUNDAY, SUNDAY + LOOK, doing={1: fail}
    )

    assert failed.printed.startswith("Sleeper could not be read just now (")
    assert failed.printed.endswith("). Trying again.\n")
    assert failed.printed.count("\n") == 1
    assert "  Week 15 counts only for players whose game has not kicked off. " in at.printed


def test_a_trade_of_players_shows_once_the_values_are_worked_out_again(watched: Watched) -> None:
    fake, data = drafting(), week_15(KC=3)
    rosters = fake.routes[f"{LEAGUE}/rosters"]

    def trade() -> None:
        """The rival picks up Wire Wonder, and has your running back from you."""
        rosters[1]["players"] = ["201", "102"]
        rosters[0]["players"].remove("102")
        rosters[0]["starters"][1] = "0"

    _, at, _ = watched(fake, data, SUNDAY - timedelta(hours=1), SUNDAY, doing={1: trade})

    assert "Wire Wonder" not in at.printed
    # What a player adds goes by the team you have now.
    assert " Spare Back (RB, GB)                         8.5    +8.5   1 wk    +8.5\n" in at.printed
    fresh = watched.fresh(fake, data)
    assert at.printed.strip() in fresh


def test_a_league_with_no_draft_left_to_follow_is_left_alone(watched: Watched) -> None:
    """Its draft ends while the other league's goes on."""
    fake, data = dynasty_sleeper({"season_type": "regular", "week": 15}), week_15(KC=3)
    with_draft(fake)
    other_draft(fake, OTHER_LEAGUE_ID)
    path = f"/draft/{OTHER_DRAFT_ID}"

    _, both, over, at, _ = watched(
        fake,
        data,
        SUNDAY - timedelta(hours=1),
        SUNDAY,
        SUNDAY + LOOK,
        SUNDAY + timedelta(hours=3),
        doing={2: lambda: fake.routes[path].update(status="complete")},
    )

    assert f"\n{DYNASTY} (2026): " in both.printed
    assert f"\n\n{REDRAFT} (2026): " in both.printed
    assert "): over, 0 of 6 picks made." in over.printed
    assert not [asked for asked in at.requests if OTHER_LEAGUE_ID in asked or path in asked]
    assert "  Values for weeks 16 to 17 and the seasons after this one, " in at.printed
    assert REDRAFT not in at.printed


def test_a_forecast_of_the_next_season_holds_through_a_kickoff_of_this_one(
    watched: Watched,
) -> None:
    """The dynasty league's last week is over, so it drafts for 2027 while week 18 is played."""
    fake, data = dynasty_sleeper(WEEK_18), season_dataset(played=17)
    with_draft(fake, season="2027")
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = []
    kickoff = FIRST_GAME + 17 * WEEK

    start, at, _ = watched(fake, data, kickoff - timedelta(hours=1), kickoff)

    assert "  Forecast for 2027, weeks 1 to 17, and the 5 seasons after it, " in start.printed
    assert at == Look("", each_read())


def test_the_first_game_of_a_season_puts_the_league_s_values_in_the_forecast_s_place(
    watched: Watched,
) -> None:
    fake, data = dynasty_sleeper(PRESEASON), with_2027(season_dataset())
    with_rookie_draft(fake)

    start, at, after, _ = watched(
        fake, data, FIRST_GAME_2027 - LOOK, FIRST_GAME_2027, FIRST_GAME_2027 + LOOK
    )

    assert "  Forecast for 2027, weeks 1 to 17, " in start.printed
    assert "  Values for weeks 2 to 17 and the seasons after this one, " in at.printed
    fresh = watched.fresh(fake, data)
    assert at.printed.strip() in fresh
    assert after == Look("", each_read(RENEWED_DRAFT_ID))


def test_the_first_kickoff_takes_no_rookie_off_a_draft_under_way(
    watched: Watched, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The best player of a draft begun an hour before the season's first game is a rookie, and
    his NFL team plays on the Sunday (#612)."""
    fake, data = first_weekend()
    picks, read = fake.routes[f"/draft/{DRAFT_ID}/picks"], list[int]()

    def load(season: int, *_: object) -> PastSeasons:
        read.append(season)
        return past_first_weekend(season)

    monkeypatch.setattr(cli, "load_past_seasons", load)

    start, at, after, picked, _ = watched(
        fake,
        data,
        *(THURSDAY - timedelta(hours=1), THURSDAY, THURSDAY + LOOK, THURSDAY + 2 * LOOK),
        doing={3: lambda: picks.append(pick_json(1, "901", 1))},
    )

    ann = "Ann Sample (RB, SEA) [rookie, NFL pick 1]"
    assert f"\n   1. {ann} " in start.printed
    assert f"\n   2. {ann} " in at.printed
    assert f"\n  {FORECAST_LINE}\n" in at.printed
    assert after == Look("", each_read())
    assert f"  Your picks: 1.01 {ann.partition(' [')[0]}.\n" in picked.printed
    assert ann not in picked.printed
    # The kickoff goes by the seasons read for the board before it.
    assert read == [2027]
    assert picked.printed.strip() in watched.fresh(fake, data)


def test_the_leagues_of_both_seasons_are_told_apart(watched: Watched) -> None:
    """One league drafts for 2027 as its first game kicks off, and the other, not renewed, is
    still read from the season before. The forecast both had ends then."""
    fake, data = dynasty_sleeper(PRESEASON), with_2027(season_dataset())
    renew(fake, redraft=True)
    fake.routes[LEAGUES_2027].pop(0)
    (redraft,) = fake.routes[LEAGUES_2027]
    other_draft(fake, redraft["league_id"])
    with_draft(fake, season="2027")

    start, at, after, _ = watched(
        fake, data, FIRST_GAME_2027 - LOOK, FIRST_GAME_2027, FIRST_GAME_2027 + LOOK
    )

    assert start.printed.count("  Forecast for 2027, weeks 1 to ") == 2
    assert f"\n{REDRAFT} (2027): Synthetic Squad\n  Values for weeks 2 to 16, " in at.printed
    assert f"{DYNASTY} (2026): Synthetic Squad\n  Values for the seasons from 2027 on" in at.printed
    assert after.printed == ""
    fresh = watched.fresh(fake, data)
    assert at.printed.strip() in fresh


def test_the_last_kickoff_of_a_league_s_season_ends_the_watch_with_the_reason(
    watched: Watched,
) -> None:
    fake, data = drafting(), waiver_dataset()
    set_week(fake, 17)
    kickoff = SUNDAY + 2 * WEEK

    _, at = watched(fake, data, kickoff - timedelta(hours=1), kickoff)

    title = "Synthetic League (2026): Synthetic Squad"
    assert at.printed == (f"\n{title}\n  {nothing_left(Out.KICKED_OFF)}\n{NOTHING_TO_FOLLOW}\n")
    assert ALL_OVER not in at.printed


def test_a_watch_that_leaves_a_draft_behind_does_not_say_that_every_draft_is_over(
    watched: Watched,
) -> None:
    """One league's draft ends. The other's goes on past its league's last kickoff."""
    fake = dynasty_sleeper({"season_type": "regular", "week": 16})
    data = season_dataset(played=15)
    with_draft(fake)
    other_draft(fake, OTHER_LEAGUE_ID)
    kickoff = FIRST_GAME + 15 * WEEK

    _, over, at = watched(
        fake,
        data,
        *(kickoff - timedelta(hours=1), kickoff - LOOK, kickoff),
        doing={1: lambda: fake.routes[f"/draft/{DRAFT_ID}"].update(status="complete")},
    )

    assert f"\n{DYNASTY} (2026): " in over.printed
    assert "): over, 0 of 6 picks made." in over.printed
    assert at.printed == (
        f"\n{REDRAFT} (2026): Synthetic Squad\n  {nothing_left(Out.KICKED_OFF)}\n"
        f"{NOTHING_TO_FOLLOW}\n"
    )


def test_the_seasons_before_the_next_are_asked_for_again_when_they_cannot_be_read(
    watched: Watched, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once every game of a dynasty league's last week has kicked off it drafts for the next
    season, whose forecast reads them."""
    fake, data = dynasty_sleeper(WEEK_17), season_dataset(played=16)
    with_draft(fake)
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = []
    kickoff, error = FIRST_GAME + 16 * WEEK, "Could not load nflverse's past seasons: no network"
    answers: list[PastSeasons | None] = [None, past_seasons(2027)]

    def load(*_: object) -> PastSeasons:
        answer = answers.pop(0)
        if answer is None:
            raise NflverseError(error)
        return answer

    monkeypatch.setattr(cli, "load_past_seasons", load)

    _, failed, at, _ = watched(fake, data, kickoff - timedelta(hours=1), kickoff, kickoff + LOOK)

    assert failed.printed == (
        f"nflverse could not be read just now ({error}), so the values are those from before the "
        "last kickoff. Trying again.\n"
    )
    assert "  Forecast for 2027, weeks 1 to 17, and the 5 seasons after it, " in at.printed
