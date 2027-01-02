"""The values' words, for made-up players and leagues. Nothing here is real league data."""

from dataclasses import replace
from typing import Any

import pytest

from sportstools.lineup.playoffs import Out
from sportstools.places import COMMANDS
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import League
from sportstools.values.pick_report import PICKS_NOTE
from sportstools.values.report import (
    ENDED_HOW,
    THIS_SEASON_NOTE,
    UNSIGNED_NOTE,
    TeamValues,
    ValuesReport,
    begun_line,
    covers_line,
    ended_note,
    estimates_note,
    idle_line,
    kept_line,
    later_note,
    lead_lines,
    notes_for,
    render_text,
    replacement_line,
    seasons_label,
    unvalued_line,
    weights_line,
)
from sportstools.values.worth import Ended, LeagueValues, PlayerValue, Replacement
from tests.lineup.builders import player, team_lineup

RUNNER = player("Rush Carrier", "RB", 12.0, team="DAL")
CATCHER = player("Wire Wonder", "WR", 14.0, team=None, unsigned=True)
ROOKIE = player("New Signing", "WR", None)
OVER = Ended(2026, 18)
# The season goes on, and no week left of it counts for your team.
OUT = Ended(2026, 15, Out.PLACES)


def ended(cap: int | None = None, found: Ended = OVER, *values: PlayerValue) -> LeagueValues:
    """A dynasty league's values once its season is over: two players with later seasons."""
    listed = values or (
        PlayerValue(CATCHER, 0.0, 0, 0.0, 14.0, later=1234.5, seasons=6.25),
        PlayerValue(RUNNER, 0.0, 0, 0.0, 12.0, later=80.0, seasons=2.0),
    )
    levels = {"RB": Replacement("RB", 24, 7.25), "WR": Replacement("WR", 36, 8.0)}
    return LeagueValues((), 12, listed, levels, True, cap, found)


def in_season(*, later: bool = False, cap: int | None = None) -> LeagueValues:
    values = (PlayerValue(RUNNER, 36.0, 3, 20.0, 12.0, later=80.0 if later else None),)
    return LeagueValues((15, 16, 17), 12, values, {}, later, cap)


def team(
    values: LeagueValues | None, name: str = "Everlasting League", **fields: Any
) -> TeamValues:
    league = League.model_validate({"league_id": name, "name": name, "season": "2026"})
    lineup = team_lineup([("RB", RUNNER)], [ROOKIE])
    return TeamValues(LeagueLineup(league, lineup), values, **fields)


def notes(*values: LeagueValues | None) -> list[str]:
    return notes_for(ValuesReport(2026, None, [team(each) for each in values]), COMMANDS)


def test_once_the_season_is_over_the_seasons_counted_are_said() -> None:
    mine = frozenset({"Rush Carrier", "New Signing"})
    shown = team(ended(), mine=mine, taken=mine)

    text = render_text(ValuesReport(2026, None, [shown], top=2))

    assert text.splitlines()[:14] == [
        "Everlasting League (2026): Synthetic Squad",
        (
            "  Values for the seasons from 2027 on, with 12 teams. This league's 2026 season is "
            "over, so nothing of it counts."
        ),
        ("  Replacement level, in points a game: RB 7.2 (the 25th best); WR 8.0 (the 37th best)."),
        "",
        "      Your players                              Per game  Seasons    Later",
        "      Rush Carrier (RB, DAL)                        12.0      2.0    +80.0",
        (
            "      Not valued: 1 with no games to go by, no slot to start in, or no NFL team and "
            "no game in 2026."
        ),
        "",
        "      The 2 most valuable in the league         Per game  Seasons    Later",
        "   1. Wire Wonder (WR) [Unsigned]                   14.0      6.2  +1234.5  free agent",
        "   2. Rush Carrier (RB, DAL)                        12.0      2.0    +80.0  yours",
        "",
        ENDED_HOW,
        ended_note(OVER, None),
    ]
    assert text.splitlines()[14:] == [
        UNSIGNED_NOTE,
        PICKS_NOTE,
        estimates_note(COMMANDS),
        ATTRIBUTION,
    ]


@pytest.mark.parametrize(
    ("cap", "seasons"),
    [
        (None, "the seasons from 2027 on"),
        (1, "the 2027 season"),
        (3, "the 2027 to 2029 seasons"),
    ],
)
def test_a_cap_is_said_in_the_line_and_the_note(cap: int | None, seasons: str) -> None:
    assert seasons_label(2026, cap) == seasons
    assert covers_line(ended(cap)).startswith(f"Values for {seasons}, with 12 teams.")
    assert f"the values count {seasons} and nothing of 2026." in ended_note(OVER, cap)


def test_the_note_says_why_the_season_s_last_week_is_left_out() -> None:
    rested = (
        "from his games before week 18, because many starters are rested in the season's last "
        "week. That week's games count again from the next season's week 1. Seasons is"
    )

    assert rested in ended_note(OVER, None)
    # A league whose playoffs end in week 16 is over in week 17, before any starter rests.
    assert "from his games before week 17. Seasons is" in ended_note(Ended(2026, 17), None)


def test_a_team_that_is_out_is_told_so_and_shown_the_later_values_alone() -> None:
    mine = frozenset({"Rush Carrier", "New Signing"})
    values = ended(None, OUT, PlayerValue(RUNNER, 0.0, 0, 0.0, 12.0, later=80.0, seasons=2.0))

    text = render_text(ValuesReport(2026, 15, [team(values, mine=mine, taken=mine)], top=1))

    lines, note, estimates = text.splitlines(), ended_note(OUT, None), estimates_note(COMMANDS)
    assert lines == [
        "Everlasting League (2026): Synthetic Squad",
        (
            "  Values for the seasons from 2027 on, with 12 teams. Your team can no longer play "
            "for first, second or third place, so nothing of 2026 counts."
        ),
        "  Replacement level, in points a game: RB 7.2 (the 25th best); WR 8.0 (the 37th best).",
        "",
        "      Your players                              Per game  Seasons    Later",
        "      Rush Carrier (RB, DAL)                        12.0      2.0    +80.0",
        # The values come from the weeks left, as they do while the season is played.
        "      Not valued: 1 with no projection or no slot to start in.",
        "",
        "      The 1 most valuable in the league         Per game  Seasons    Later",
        "   1. Rush Carrier (RB, DAL)                        12.0      2.0    +80.0  yours",
        "",
        ENDED_HOW,
        note,
        PICKS_NOTE,
        estimates,
        ATTRIBUTION,
    ]


def test_the_note_on_a_team_that_is_out_says_where_the_points_a_game_come_from() -> None:
    note = ended_note(OUT, 2)
    before = ended_note(replace(OUT, out=Out.PLAYOFFS), None)

    assert (
        "Where your team in a dynasty league can no longer play for first, second or third "
        "place, the values count the 2027 to 2028 seasons and nothing of 2026. Per game is what "
        "a player is projected to score in a game he plays, on average over the weeks left. "
        "Seasons is how many seasons he is expected to play after this one, from"
    ) in note
    assert (
        "Where your team in a dynasty league can no longer make the playoffs, the values count "
        "the seasons from 2027 on and nothing of 2026."
    ) in before


def test_a_week_with_no_game_in_the_playoffs_is_said_to_count_nothing() -> None:
    values = replace(in_season(), weeks=(16, 17), idle=(15,))
    line = (
        "Your team has no game in week 15 of the league's playoffs, so nobody's points then are "
        "counted, and a value is what a player is worth to you."
    )

    lead, level, none = lead_lines(values), replacement_line(values), idle_line(in_season())

    assert lead == ["Values for weeks 16 to 17, with 12 teams.", line, level]
    assert none is None


@pytest.mark.parametrize(
    ("weeks", "line"),
    [
        (
            (15, 16, 17),
            "Week 15 counts only for players whose game has not kicked off. One who has played is "
            "set against the replacement player over the weeks after it.",
        ),
        ((16, 17), "Every game of week 15 has kicked off, so it is not counted."),
        (
            (15,),
            "Week 15 counts only for players whose game has not kicked off. One who has played is "
            "worth nothing more this season.",
        ),
    ],
    ids=["some", "all", "last-week"],
)
def test_once_a_game_has_kicked_off_what_counts_of_the_week_is_said(
    weeks: tuple[int, ...], line: str
) -> None:
    values = replace(in_season(), weeks=weeks, begun=15)

    lead, [_, counts, *_] = lead_lines(values), notes(values)

    assert begun_line(in_season()) is None
    assert lead == [covers_line(values), line, replacement_line(values)]
    assert "counts nothing, and nor does this week once a player's game has kicked off." in counts


CUT = player("Cut Man", "WR", None, team=None)
HURT = player("Hurt Man", "RB", None, team=None, injury_status="IR")
# Before a season begins, one with no NFL team counts if he played in the season before.
OLD_HAND = player("Old Hand", "WR", None, team=None, missed=2026)
OTHERS = "no projection or no slot to start in"


@pytest.mark.parametrize(
    ("left_out", "why"),
    [
        ((ROOKIE,), OTHERS),
        ((CUT,), "no NFL team"),
        ((CUT, HURT), "no NFL team"),
        ((CUT, ROOKIE), f"no NFL team, {OTHERS}"),
        ((OLD_HAND,), "no NFL team and no game in 2026"),
        ((ROOKIE, OLD_HAND), f"no NFL team and no game in 2026, {OTHERS}"),
        # With a team he would have no value either: the projections do not cover punters.
        ((player("Long Punter", "P", None, team=None, missed=2026),), OTHERS),
        # A defender is valued as the others are.
        (
            (player("Stout Tackler", "LB", None, team=None, missed=2026),),
            "no NFL team and no game in 2026",
        ),
        # He counts with no team, so it is his position that no slot takes.
        ((player("Kick Booter", "K", 8.0, team=None, unsigned=True),), OTHERS),
        # Sleeper's list does not have him, so nothing is known of his team.
        ((PlayerOutlook("999", "Unknown player 999"),), OTHERS),
    ],
)
def test_a_player_left_out_for_having_no_nfl_team_is_said_to_have_none(
    left_out: tuple[PlayerOutlook, ...], why: str
) -> None:
    values = in_season()
    outlooks = {outlook.player_id: outlook for outlook in (RUNNER, *left_out)}

    found = team(values, mine=frozenset(outlooks), outlooks=outlooks)

    assert unvalued_line(found, values) == f"Not valued: {len(left_out)} with {why}."


def test_a_player_with_a_value_does_not_say_why_another_has_none() -> None:
    values = replace(in_season(), values=(PlayerValue(CATCHER, 36.0, 3, 20.0),))
    outlooks = {outlook.player_id: outlook for outlook in (CATCHER, ROOKIE)}

    found = team(values, mine=frozenset(outlooks), outlooks=outlooks)

    assert unvalued_line(found, values) == f"Not valued: 1 with {OTHERS}."


def test_a_league_with_nothing_left_to_count_says_so_in_place_of_its_values() -> None:
    over = "This league's season is over: its playoffs ended in week 16."

    text = render_text(ValuesReport(2026, 18, [team(None, "One Year League", over=over)]))

    assert text.startswith(f"One Year League (2026): Synthetic Squad\n  {over}\n")
    assert "You have no team" not in text


def test_the_notes_follow_the_kinds_of_league_shown() -> None:
    how, weeks, estimates = notes(None)
    later = in_season(later=True, cap=2)

    # Before anything is over the notes are what they were.
    assert notes(in_season(), later) == [how, weeks, later_note(2), THIS_SEASON_NOTE, estimates]
    # Between seasons the weeks' notes are left out, unless a league still counts weeks.
    only = PlayerValue(RUNNER, 0.0, 0, 0.0, 12.0)
    assert notes(ended(None, OVER, only)) == [
        ENDED_HOW,
        ended_note(OVER, None),
        PICKS_NOTE,
        estimates,
    ]
    assert notes(later, ended(2)) == [
        how,
        weeks,
        later_note(2),
        ended_note(OVER, 2),
        UNSIGNED_NOTE,
        PICKS_NOTE,
        estimates,
    ]


def test_an_unsigned_player_before_the_season_is_marked_and_explained() -> None:
    values = (PlayerValue(CATCHER, 30.0, 17, 10.0, 14.0, later=50.0, seasons=4.0),)
    shown = LeagueValues((1, 2), 12, values, {}, True)

    text = render_text(ValuesReport(2027, 1, [team(shown)]))

    assert "Wire Wonder (WR) [Unsigned]" in text
    assert UNSIGNED_NOTE in text
    assert PICKS_NOTE not in text


def test_the_page_of_leagues_says_what_a_dynasty_league_counts() -> None:
    assert kept_line(2026) == (
        "With no week of 2026 left, a dynasty league's values and trades count the seasons from "
        "2027 on:"
    )


def test_a_league_that_cuts_a_team_each_week_says_its_values_count_at_your_chance() -> None:
    plain = in_season()
    weighted = replace(plain, weights={15: 1.0, 16: 0.72, 17: 0.4})
    line = (
        "This league cuts the lowest score each week, so each week after week 15 counts at the "
        "chance your team is still in then: 72% in week 16 and 40% in week 17. Every player "
        "counts at your team's chance, so a value is what he is worth to you."
    )

    assert weights_line(plain) is None
    assert lead_lines(plain) == [covers_line(plain), replacement_line(plain)]
    assert weights_line(weighted) == line
    assert lead_lines(weighted) == [covers_line(weighted), replacement_line(weighted), line]
    text = render_text(ValuesReport(2026, 15, [team(weighted)]))
    assert f"  {replacement_line(weighted)}\n  {line}\n" in text
