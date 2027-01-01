"""What `values` and `trade` count for a team in a league with playoffs, by the owner's rule:
only the weeks that may still bring it first, second or third place, each team in a trade its
own, and the draft board and the reviews every week as before. Against the fake Sleeper and
synthetic data: nothing here is real league data.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.playoffs import EVERY_WEEK, Out
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.models import RESEEDED, TWO_WEEK_ROUNDS
from sportstools.trades.analysis import TradeAnalysis, TradeError
from sportstools.trades.report import ended_line, no_verdict
from sportstools.trades.report import ended_note as trade_note
from sportstools.values.report import covers_line, ended_note, idle_line, nothing_left
from sportstools.values.worth import Ended, LeagueValues
from sportstools.waivers.report import no_moves
from sportstools.weekly import (
    ONLY_DYNASTY,
    player_values,
    review_worth,
    team_trade,
    team_values,
    trade_teams,
)
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.draft.builders import with_draft
from tests.fakes import LEAGUE_ID, FakeSleeper, guillotine_json
from tests.playoff_league import (
    BRACKET,
    FOUR,
    LEAGUE,
    ROSTERS,
    playoff_dataset,
    record,
    swapped,
    week_of,
    without,
)
from tests.test_cli_matchups import FRIDAY
from tests.test_cli_playoff_weeks import (
    FIRST_ROUND,
    MONDAY,
    WEEK,
    dynasty,
    four,
    missed,
    race,
    reseeding,
    scores,
    six,
    won,
)
from tests.test_cli_weights import counting, section

OUT = Ended(2026, 15, Out.PLACES)
# Your player given, and the other team's got.
GIVE, GET = "Rush Carrier", "Third Back"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def partner(fake: FakeSleeper, team: int) -> FakeSleeper:
    """The league with no players on any team but yours and `team`, since the made-up teams
    share theirs: what is got then comes from that one."""
    for roster in fake.routes[ROSTERS][1:]:
        if roster["roster_id"] != team:
            roster |= {"players": [], "starters": ["0"] * 5}
    return fake


def values_of(fake: FakeSleeper, **when: Any) -> LeagueValues | str | None:
    """The values `values` shows for your team, or why it shows none."""
    context, entry = week_of(fake, **when)
    (team,) = player_values(context, [entry], 20).teams
    return team.values or team.over


def whole(fake: FakeSleeper, **when: Any) -> LeagueValues:
    """The values with every week left counted, as the draft board and the reviews read them."""
    context, entry = week_of(fake, **when)
    found = team_values(context, entry).values
    assert found is not None
    return found


def traded(fake: FakeSleeper, get: str = GET, **when: Any) -> TradeAnalysis:
    context, entry = week_of(fake, **when)
    return team_trade(context, entry, [GIVE], [get]).analysis


def run(fake: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        [*argv, "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=playoff_dataset(),
    )


def trade(fake: FakeSleeper, settings: Settings) -> int:
    return run(fake, settings, "trade", "--give", GIVE, "--get", GET)


# `values`.


def test_values_leave_out_a_bye_week_and_say_so(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(six(), settings, "values", "--top", "2")

    found = section(capsys.readouterr().out)
    assert code == 0
    assert found[1:3] == [
        "  Values for weeks 16 to 17, with 8 teams.",
        (
            "  Your team has no game in week 15 of the league's playoffs, so nobody's points then "
            "are counted, and a value is what a player is worth to you."
        ),
    ]


def test_a_bye_takes_its_week_from_every_player_s_points_and_nothing_from_later_seasons() -> None:
    fake = six(type=2)

    found, full = values_of(fake), whole(fake)

    assert isinstance(found, LeagueValues)
    assert (found.weeks, found.idle) == ((16, 17), (15,))
    assert (full.weeks, full.idle) == ((15, 16, 17), ())
    # Rush Carrier plays in each of the three weeks.
    mine, all_weeks = found.get("102"), full.get("102")
    assert mine is not None
    assert all_weeks is not None
    assert (mine.weeks, all_weeks.weeks) == (2, 3)
    assert mine.points < all_weeks.points
    assert mine.rate == all_weeks.rate
    later, full_later = found.later(), full.later()
    assert later
    assert later == full_later
    assert found.rates == full.rates


def test_both_weeks_of_a_bye_over_two_are_left_out() -> None:
    records = {team: record(11 - team, team) for team in range(1, 9)}
    fake = six(
        pairs={12: FIRST_ROUND, 13: FIRST_ROUND},
        records=records,
        playoff_week_start=12,
        playoff_round_type=TWO_WEEK_ROUNDS,
    )

    found = values_of(fake, week=12, now=FRIDAY - 3 * WEEK)

    assert isinstance(found, LeagueValues)
    assert (found.weeks, found.idle) == ((14, 15, 16, 17), (12, 13))


def still_in() -> FakeSleeper:
    return four()


def lost_semifinal() -> FakeSleeper:
    return four(points={15: scores(4, 2)})


def no_bracket() -> FakeSleeper:
    fake = four()
    del fake.routes[BRACKET]
    return fake


@pytest.mark.parametrize("league", [still_in, lost_semifinal, no_bracket])
def test_every_week_counts_while_a_team_may_still_play_for_a_place(
    league: Callable[[], FakeSleeper],
) -> None:
    # Once week 15 is over, the loser of a semifinal has the game for third place to come.
    now = MONDAY if league is lost_semifinal else FRIDAY

    found, full = values_of(league(), now=now), whole(league(), now=now)

    assert found == full


@pytest.mark.parametrize(
    ("kind", "after"), [({}, ""), ({"type": 1}, f" {ONLY_DYNASTY}"), ({"best_ball": 1}, "")]
)
def test_outside_a_dynasty_league_a_team_that_is_out_has_no_values(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    kind: dict[str, int],
    after: str,
) -> None:
    runs = counting(monkeypatch)

    code = run(missed(**kind), settings, "values")

    found = section(capsys.readouterr().out)
    line = nothing_left(Out.PLACES)
    assert code == 0
    assert found[1:] == [f"  {line}{after}"]
    assert line == (
        "Your team can no longer play for first, second or third place, so nothing is left this "
        "season for a player to be worth."
    )
    assert runs == []


def test_a_semifinal_s_loser_with_no_game_for_third_place_has_no_values() -> None:
    fake = four(without(FOUR, 4), points={15: scores(4, 2)})

    before, after = values_of(fake), values_of(fake, now=MONDAY)

    line = nothing_left(Out.PLACES)
    assert isinstance(before, LeagueValues)
    assert after == line


def test_a_team_out_on_wins_has_no_values_while_the_regular_season_goes_on() -> None:
    records = won(3, 10, 9, 8, 5, 7, 4, 2, played=12)
    when: dict[str, Any] = {"week": 13, "now": FRIDAY - 2 * WEEK}

    out = values_of(race(13, records), **when)
    unsure = values_of(race(13, records, divisions=2), **when)

    line = nothing_left(Out.PLAYOFFS)
    assert out == line
    # With divisions who gets in is not certain, so every week counts.
    assert isinstance(unsure, LeagueValues)
    assert (unsure.weeks, unsure.idle) == ((13, 14, 15, 16), ())


@pytest.mark.parametrize("picked", [14, 16])
def test_picking_a_later_week_gives_a_team_out_on_wins_no_values_and_no_trade(picked: int) -> None:
    records = won(3, 10, 9, 8, 5, 7, 4, 2, played=12)
    when: dict[str, Any] = {"week": picked, "now": FRIDAY - 2 * WEEK, "current": 13}

    found = values_of(race(13, records), **when)
    teams = trade_teams(*week_of(race(13, records), **when))

    nothing, refused = nothing_left(Out.PLAYOFFS), no_verdict(Out.PLAYOFFS)
    assert found == nothing
    assert teams.over == refused


def test_a_bye_between_two_weeks_that_count_is_left_out_of_the_weeks_named() -> None:
    # Week 14's games are over and in the standings, and Sleeper has not moved on to week 15.
    when: dict[str, Any] = {"week": 14, "now": MONDAY - WEEK}

    found = values_of(six(week=14), **when)

    assert isinstance(found, LeagueValues)
    covers = covers_line(found)
    assert (found.weeks, found.idle) == ((14, 16, 17), (15,))
    assert covers == "Values for weeks 14, 16 and 17, with 8 teams."


def test_a_dynasty_team_that_is_out_has_the_later_values_it_had(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = dynasty()

    found, full = values_of(fake), whole(fake)
    code = run(dynasty(), settings, "values", "--top", "2")

    out = capsys.readouterr().out
    assert code == 0
    assert isinstance(found, LeagueValues)
    assert found.ended == OUT
    later, full_later = found.later(), full.later()
    assert later
    assert later == full_later
    assert {value.value for value in found.values} == {0.0}
    lines = section(out)
    assert lines[1] == (
        "  Values for the seasons from 2027 on, with 8 teams. Your team can no longer play for "
        "first, second or third place, so nothing of 2026 counts."
    )
    note = ended_note(OUT, None)
    assert note in out


def test_a_user_with_no_team_gets_what_they_got() -> None:
    fake = missed()
    fake.routes[ROSTERS][0]["owner_id"] = None

    found = values_of(fake)

    assert found is None


def test_values_read_this_week_s_games_and_the_bracket_and_run_no_more_projections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs = counting(monkeypatch)
    plain, entry = week_of(six(playoff_week_start=0))
    fake = six()
    context, same = week_of(fake)
    fake.requests.clear()

    player_values(context, [same], 20)
    asked, ran = set(fake.requests), [week for week, _ in runs]
    runs.clear()
    player_values(plain, [entry], 20)
    without_any = [week for week, _ in runs]

    assert asked == {f"{LEAGUE}/matchups/15", BRACKET}
    assert ran == without_any == [15, 16, 17]


def cutting() -> FakeSleeper:
    """The league as one that cuts a team each week, which Sleeper gives a week for its
    playoffs too."""
    fake = missed()
    changed = guillotine_json()["settings"] | {"playoff_week_start": 15}
    fake.routes[LEAGUE]["settings"] = changed
    return fake


@pytest.mark.parametrize("league", [cutting, lambda: missed(playoff_week_start=0)])
def test_leagues_without_playoffs_and_those_that_cut_a_team_count_as_before(
    league: Callable[[], FakeSleeper],
) -> None:
    context, entry = week_of(league())

    found = player_values(context, [entry], 20).teams[0]
    full = team_values(context, entry)

    assert found.values is not None
    assert found.values == full.values
    assert found.values.idle == EVERY_WEEK.idle


# What must not change: the draft board and the reviews read every week.


def test_the_draft_board_counts_every_week_and_says_where_values_do_not(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = six()
    with_draft(fake)

    drafting = run(fake, settings, "draft", "--top", "1")
    board = capsys.readouterr().out
    valuing = run(fake, settings, "values", "--top", "1")
    values = capsys.readouterr().out

    assert (drafting, valuing) == (0, 0)
    assert "  Values for weeks 15 to 17, with 8 teams." in board
    assert "  Values for weeks 16 to 17, with 8 teams." in values
    assert (
        "The players still there are ranked by each league's values, as `sportstools values` "
        "gives them, but with every week up to the league's last counted, whether or not it can "
        "still bring your team first, second or third place."
    ) in board


@pytest.mark.parametrize("kind", [0, 2])
def test_the_worth_today_the_reviews_read_counts_every_week(kind: int) -> None:
    # The team has missed the playoffs, and the same league with no bracket to read says nothing.
    unread = missed(type=kind)
    del unread.routes[BRACKET]

    out = review_worth(*week_of(missed(type=kind)))
    plain = review_worth(*week_of(unread))

    assert not isinstance(out, str)
    assert out == plain
    worth = {found.season for found in out.worths.values()}
    assert worth != {0.0}


# `trade`.


def test_each_team_in_a_trade_counts_its_own_weeks(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # You have a bye, and team 3 plays in week 15.
    found = traded(partner(six(), 3))
    code = trade(partner(six(), 3), settings)

    lines = section(capsys.readouterr().out)
    assert code == 0
    assert lines[1] == "  A trade with Team 3, counted over weeks 15 to 17."
    assert lines[4] == (
        "  Your team has no game in week 15 of the league's playoffs, so nothing the trade does "
        "then counts for you."
    )
    assert [week.week for week in found.yours.weeks] == [16, 17]
    assert [week.week for week in found.theirs.weeks] == [15, 16, 17]


def test_the_other_team_s_bye_counts_nothing_for_it_alone() -> None:
    # Yours is the third seed, so it plays in week 15 while teams 2 and 3 have byes.
    records = {1: record(11, 3), 3: record(13, 1)}
    pairs = {15: [(1, 6), (4, 5), (7, 8)]}
    fake = six(swapped(six().routes[BRACKET], 1, 3), pairs=pairs, records=in_places(records))

    found = traded(partner(fake, 3))

    assert [week.week for week in found.yours.weeks] == [15, 16, 17]
    assert [week.week for week in found.theirs.weeks] == [16, 17]
    assert (found.yours.idle, found.theirs.idle) == ((), (15,))


def in_places(changed: dict[int, dict[str, int]]) -> dict[int, dict[str, int]]:
    """Records that seed the teams by their ids, but for those in `changed`."""
    return {team: record(14 - team, team) for team in range(1, 9)} | changed


def test_a_trade_outside_a_dynasty_league_gets_no_verdict_for_a_team_that_is_out(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = counting(monkeypatch)

    code = trade(partner(missed(), 3), settings)
    plain = capsys.readouterr()
    keeper = trade(partner(missed(type=1), 3), settings)

    line = no_verdict(Out.PLACES)
    assert (code, keeper) == (1, 1)
    assert (plain.out, plain.err) == ("", f"error: {line}\n")
    after = capsys.readouterr().err
    assert after == f"error: {line} {ONLY_DYNASTY}\n"
    assert runs == []


def test_a_team_that_is_out_is_told_so_before_the_trade_it_names_is_looked_at() -> None:
    context, entry = week_of(missed())

    with pytest.raises(TradeError) as refused:
        team_trade(context, entry, ["Nobody"], ["Nobody Else"])
    teams = trade_teams(context, entry)

    line = no_verdict(Out.PLACES)
    said = str(refused.value)
    assert said == line
    assert (teams.over, teams.others) == (line, ())


def test_nothing_counts_for_another_team_that_is_out() -> None:
    # Team 7 missed the playoffs.
    found = traded(partner(six(), 7))

    other = found.theirs
    assert other.ended == OUT
    assert (other.weeks, other.gain, other.later, other.drops) == ((), 0.0, 0.0, ())
    assert [week.week for week in found.yours.weeks] == [16, 17]


def test_a_dynasty_team_that_is_out_trades_for_the_seasons_to_come(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    found = traded(partner(dynasty(), 3))
    worth = whole(partner(dynasty(), 3)).later()
    code = trade(partner(dynasty(), 3), settings)

    out = capsys.readouterr().out
    assert code == 0
    yours = found.yours
    assert (yours.weeks, yours.gain, yours.ended) == ((), 0.0, OUT)
    # Rush Carrier for Third Back, at the later values every week left gives them.
    assert yours.later == pytest.approx(worth["532"] - worth["102"])
    assert [week.week for week in found.theirs.weeks] == [15, 16, 17]
    line, lead = ended_line(OUT), section(out)
    assert lead[4] == f"  {line}"
    note = trade_note(OUT, None)
    assert note in out


def test_a_dynasty_trade_with_a_team_that_is_out_counts_your_weeks_as_they_are() -> None:
    plain = traded(partner(four(type=2), 3))
    # The same trade with team 7, which has the same players and missed the playoffs.
    found = traded(partner(four(type=2), 7))

    assert found.yours.gain == pytest.approx(plain.yours.gain)
    assert found.yours.later == pytest.approx(plain.yours.later)
    assert found.yours.chance == pytest.approx(plain.yours.chance)
    assert plain.theirs.ended is None
    assert found.theirs.ended == OUT
    assert found.theirs.later == pytest.approx(-found.yours.later)


def test_two_dynasty_teams_that_are_out_count_no_week() -> None:
    found = traded(partner(dynasty(), 7))

    assert (found.weeks, found.ended) == ((), OUT)
    assert found.theirs.later == pytest.approx(-found.yours.later)


def test_a_trade_while_both_teams_are_in_is_as_it_was() -> None:
    unread = partner(four(), 3)
    del unread.routes[BRACKET]

    found, plain = traded(partner(four(), 3)), traded(unread)

    assert found == plain
    assert (found.yours.idle, found.theirs.idle) == ((), ())


def test_a_re_seeding_league_s_trade_follows_the_seeds() -> None:
    fake = partner(reseeding(points={15: scores(6, 4)}), 3)

    before, after = traded(fake), traded(fake, now=MONDAY)

    assert fake.routes[LEAGUE]["settings"]["playoff_seed_type"] == RESEEDED
    assert before.theirs.ended is None
    # Team 3 lost in the first round.
    assert after.theirs.ended == OUT


# The web app.


def test_the_app_tells_a_team_out_on_wins_so_in_each_week_it_offers(tmp_path: Path) -> None:
    fake = partner(race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12)), 3)
    recorder = ReviewRecorder(fake, playoff_dataset())
    recorder.now = FRIDAY - 2 * WEEK
    client = make_client(make_engine(recorder, make_settings(tmp_path)))

    def shown(page: str, week: int) -> dict[str, Any]:
        answer = client.get(f"/api/leagues/{LEAGUE_ID}/{page}", params={"week": week})
        found: dict[str, Any] = answer.json()
        return found

    weeks = set(shown("waivers", 13)["weeks"])
    said = {
        (
            shown("waivers", week)["waivers"]["no_move"],
            shown("values", week)["skipped"],
            shown("trade", week)["refused"],
        )
        for week in (13, 15, 16)
    }

    expected = {(no_moves(Out.PLAYOFFS), nothing_left(Out.PLAYOFFS), no_verdict(Out.PLAYOFFS))}
    assert weeks >= {13, 15, 16}
    assert said == expected


def test_the_app_says_what_the_commands_say(tmp_path: Path) -> None:
    def shown(fake: FakeSleeper, page: str, **params: Any) -> dict[str, Any]:
        engine = make_engine(ReviewRecorder(fake, playoff_dataset()), make_settings(tmp_path))
        answer = make_client(engine).get(f"/api/leagues/{LEAGUE_ID}/{page}", params=params)
        found: dict[str, Any] = answer.json()
        return found

    asked = {"give": "102", "get": "532"}
    bye, out, stays = (shown(partner(fake, 3), "values") for fake in (six(), missed(), dynasty()))
    on_bye, refused, later = (
        shown(partner(fake, 3), "trade", **asked) for fake in (six(), missed(), dynasty())
    )

    values = values_of(partner(six(), 3))
    after = values_of(partner(dynasty(), 3))
    assert isinstance(values, LeagueValues)
    assert isinstance(after, LeagueValues)
    idle, covers = idle_line(values), covers_line(after)
    assert bye["values"]["lead"][1] == idle
    none, nothing = nothing_left(Out.PLACES), no_verdict(Out.PLACES)
    assert (out["values"], out["skipped"]) == (None, none)
    assert stays["values"]["lead"][0] == covers
    assert stays["values"]["yours"]["header"] == ["Player", "Per game", "Seasons", "Later"]

    assert on_bye["counted"] is None
    assert "Your team has no game in week 15" in on_bye["trade"]["lead"][3]
    assert (refused["trade"], refused["refused"], refused["teams"]) == (None, nothing, [])
    line = ended_line(OUT)
    assert (later["counted"], later["trade"]["lead"][3]) == (line, line)
    assert "points after this season." in later["trade"]["yours"]["heading"]
    assert later["trade"]["values"]["header"] == ["", "Player", "Later"]
