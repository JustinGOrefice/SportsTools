"""The trade report's words, for made-up trades. Nothing here is real league data."""

from dataclasses import replace
from typing import Any

import pytest

from sportstools.places import COMMANDS, WEB_APP
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import League
from sportstools.trades.analysis import (
    Drop,
    Side,
    TradeAnalysis,
    Traded,
    TradeWeek,
    Verdict,
)
from sportstools.trades.report import (
    KEEPER_NOTE,
    NOTES,
    TradeReport,
    dynasty_note,
    notes_for,
    render_team,
    render_text,
    verdict_line,
)
from sportstools.values.worth import PlayerValue
from sportstools.waivers.targets import Target
from tests.lineup.builders import player, team_lineup

GIVEN = player("Rush Carrier", "RB", 10.0, team="DAL")
GOT = player("Wire Wonder", "WR", 14.0, team="DET")
BENCHED = player("Flex Option", "WR", 7.0, team="GB", injury_status="Questionable")


def week(gain: float, number: int = 15, **fields: Any) -> TradeWeek:
    found: dict[str, Any] = {"joins": (GOT,), "leaves": (GIVEN,), "variance": 50.0}
    return TradeWeek(number, gain, **(found | fields))


def side(verdict: Verdict = Verdict.MAKE, **fields: Any) -> Side:
    found: dict[str, Any] = {
        "team_name": "Synthetic Squad",
        "gives": (Traded(GIVEN, PlayerValue(GIVEN, 10.0, 1, 0.0)),),
        "gets": (Traded(GOT, PlayerValue(GOT, 14.0, 1, 0.0)),),
        "weeks": (week(4.0),),
        "gain": 4.0,
        "chance": 0.71,
    }
    return Side(verdict=verdict, **(found | fields))


def league(**settings: Any) -> League:
    return League.model_validate(
        {"league_id": "1", "name": "Synthetic League", "season": "2026", "settings": settings}
    )


def report(analysis: TradeAnalysis, found: League | None = None) -> TradeReport:
    entry = LeagueLineup(found or league(), team_lineup([("WR", GIVEN)]))
    return TradeReport(entry, 15, analysis)


def analysis(**fields: Any) -> TradeAnalysis:
    theirs = side(Verdict.DECLINE, team_name="Rival Squad", gain=-4.0, chance=0.29)
    found: dict[str, Any] = {"weeks": (15,), "yours": side(), "theirs": theirs}
    return TradeAnalysis(**(found | fields))


def test_a_trade_shows_both_teams_and_the_players_values() -> None:
    theirs = side(
        Verdict.DECLINE,
        team_name="Rival Squad",
        gives=side().gets,
        gets=side().gives,
        weeks=(week(-4.0, joins=(GIVEN,), leaves=(GOT,)),),
        gain=-4.0,
        chance=0.29,
    )
    yours = side(weeks=(week(4.0, leaves=(GIVEN, BENCHED)), week(0.0, 16, joins=(), leaves=())))

    text = render_team(report(analysis(weeks=(15, 16), yours=yours, theirs=theirs)))

    assert text.splitlines() == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        "  A trade with Rival Squad, counted over weeks 15 to 16.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get Wire Wonder (WR, DET).",
        "  Worth making: it clearly adds points to your lineups.",
        "",
        "  For you: +4.0 points, 71% to add points.",
        (
            "    - Week 15: +4.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL), "
            "Flex Option (WR, GB) [Questionable]."
        ),
        "    - Week 16: no change to your lineup.",
        ("  For Rival Squad: -4.0 points, 29% to add points. By these projections it costs them."),
        "    - Week 15: -4.0. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).",
        "",
        "  Value above a replacement player                    Value",
        "    Give   Rush Carrier (RB, DAL)                     +10.0",
        "    Get    Wire Wonder (WR, DET)                      +14.0",
        "    In all you give +10.0 and get +14.0, a difference of +4.0.",
    ]


def test_a_dynasty_trade_shows_what_it_adds_after_this_season() -> None:
    unvalued = player("Mystery Man", "WR", None, team="NYJ")
    later_given = PlayerValue(GIVEN, 10.0, 1, 0.0, later=100.0)
    yours = side(
        gives=(Traded(GIVEN, later_given), Traded(unvalued, None)),
        gets=(Traded(GOT, PlayerValue(GOT, 14.0, 1, 0.0)),),
        later=-100.0,
        verdict=Verdict.DECLINE,
    )

    text = render_team(report(analysis(yours=yours, counts_later=True)))

    lines = text.splitlines()
    assert lines[2] == "  You give Rush Carrier (RB, DAL) and Mystery Man (WR, NYJ)."
    assert lines[6] == "  For you: +4.0 points, 71% to add points; -100.0 after this season."
    assert lines[-6:] == [
        "  Value above a replacement player                    Value    Later    Total",
        "    Give   Rush Carrier (RB, DAL)                     +10.0   +100.0   +110.0",
        "    Give   Mystery Man (WR, NYJ)                          -        -        -",
        "    Get    Wire Wonder (WR, DET)                      +14.0        -    +14.0",
        "    In all you give +110.0 and get +14.0, a difference of -96.0.",
        "    Not valued: Mystery Man (WR, NYJ), with no projection or no slot to start in.",
    ]


@pytest.mark.parametrize(
    ("found", "line"),
    [
        (side(), "Worth making: it clearly adds points to your lineups."),
        (
            side(later=-2.0),
            "Worth making: it clearly adds points to your lineups, more than it costs after "
            "this season.",
        ),
        (
            side(gain=0.0, chance=0.5, later=25.0),
            "Worth making for the seasons after this one: it adds at least 17 points this "
            "season and after it together.",
        ),
        (
            side(Verdict.DECLINE, gain=-4.0, chance=0.2),
            "Not worth making: it clearly costs your lineups points.",
        ),
        (
            side(Verdict.DECLINE, gain=-4.0, chance=0.2, later=2.0),
            "Not worth making: it clearly costs your lineups points, more than it adds after "
            "this season.",
        ),
        (
            side(Verdict.DECLINE, gain=1.0, chance=0.52, later=-30.0),
            "Not worth making: it costs at least 17 points this season and after it together.",
        ),
        (
            side(Verdict.CLOSE, gain=1.0, chance=0.53),
            "Too close to call: the probability that it adds points to your lineups is within "
            "5 percentage points of 50%.",
        ),
        (
            side(Verdict.CLOSE, gain=0.0, chance=0.5, weeks=(week(0.0, joins=(), leaves=()),)),
            "Too close to call: it changes none of your best lineups.",
        ),
        (
            side(Verdict.CLOSE, gain=4.0, chance=0.8, later=-10.0),
            "Too close to call: it adds points this season, but costs as many or more after it.",
        ),
        (
            side(Verdict.CLOSE, gain=-4.0, chance=0.2, later=10.0),
            "Too close to call: it costs points this season, and what it adds after this "
            "season makes up for them by less than 17.",
        ),
        (
            side(Verdict.CLOSE, gain=0.0, chance=0.5, weeks=()),
            "Too close to call: no week of this season is left to count it in.",
        ),
    ],
)
def test_the_verdict_says_why(found: Side, line: str) -> None:
    assert verdict_line(found, counts_later=False) == line


def test_with_no_week_left_a_dynasty_trade_says_what_it_adds_after_this_season() -> None:
    found = side(Verdict.CLOSE, gain=0.0, chance=0.5, weeks=(), later=5.0)

    assert verdict_line(found, counts_later=True) == (
        "Too close to call: no week of this season is left, and it adds less than 17 after it."
    )
    text = render_team(report(analysis(yours=found, weeks=(), played=17, counts_later=True)))
    assert "  For you: nothing this season; +5.0 after this season." in text
    assert (
        "  A trade with Rival Squad, with no week of this season left to count: a player in "
        "it has played in week 17, the last one."
    ) in text


def test_a_week_a_player_in_the_trade_has_played_is_left_out() -> None:
    text = render_team(report(analysis(weeks=(16, 17), played=15)))

    assert (
        "  A trade with Rival Squad, counted over weeks 16 to 17, because a player in it has "
        "played in week 15."
    ) in text


@pytest.mark.parametrize(
    ("verdict", "said"),
    [
        (Verdict.MAKE, "By these projections it helps them."),
        (Verdict.CLOSE, "For them it is too close to call."),
    ],
)
def test_the_other_team_s_verdict(verdict: Verdict, said: str) -> None:
    theirs = side(verdict, team_name="Rival Squad")

    assert said in render_team(report(analysis(theirs=theirs)))


def test_the_drops_say_what_they_cost() -> None:
    dropped = player("Last Man", "WR", 3.0, team="DAL")
    yours = side(drops=(Drop(dropped, 0.0),))
    theirs = side(team_name="Rival Squad", drops=(Drop(dropped, 2.5),))

    text = render_team(report(analysis(yours=yours, theirs=theirs)))

    assert (
        "    - Drop Last Man (WR, DAL) to make room. Losing him costs your lineups nothing "
        "over these weeks, which the figures count; nobody costs less."
    ) in text
    assert (
        "    - They drop Last Man (WR, DAL) to make room. Losing him costs their lineups 2.5 "
        "points over these weeks, which the figures count; nobody costs less."
    ) in text


def test_a_dynasty_drop_says_what_it_costs_after_this_season() -> None:
    dropped = player("Last Man", "WR", 3.0, team="DAL")
    yours = side(drops=(Drop(dropped, 1.5, 40.0),))

    text = render_team(report(analysis(yours=yours, counts_later=True)))

    assert (
        "Losing him costs your lineups 1.5 points over these weeks and 40.0 after this season, "
        "which the figures count; nobody costs less this season and after it together."
    ) in text


@pytest.mark.parametrize(
    ("count", "yours", "said"),
    [
        (1, True, "To fit the roster you would drop 1 more player, and nobody else"),
        (2, False, "To fit the roster they would drop 2 more players, and nobody else"),
    ],
)
def test_drops_the_tool_cannot_choose_are_said(count: int, yours: bool, said: str) -> None:
    found = side(undropped=count)
    trade = analysis(yours=found) if yours else analysis(theirs=replace(found, team_name="R"))

    assert said in render_team(report(trade))


def test_a_pickup_for_a_spot_the_trade_frees_is_given() -> None:
    wire = player("Spare Back", "RB", 9.0, team="GB")
    pickup = Target(wire, None, 6.0, 0.88, (), None, None, ())
    yours = side(adds=(pickup,), freed=1)
    theirs = side(team_name="Rival Squad", adds=(pickup,), freed=1)

    text = render_team(report(analysis(yours=yours, theirs=theirs)))

    assert (
        "    - Pick up Spare Back (RB, GB), a free agent, for the roster spot the trade frees: "
        "+6.0 points, 88% to add points."
    ) in text
    assert "    - They can pick up Spare Back (RB, GB), a free agent, for the roster" in text
    assert "frees a roster spot" not in text


@pytest.mark.parametrize(
    ("found", "said"),
    [
        (
            side(freed=1),
            "The trade frees a roster spot that no free agent is worth picking up for.",
        ),
        (
            side(freed=2, open_before=3),
            "The trade frees 2 roster spots. You have 3 open already, so no pickup is counted "
            "for it: one worth making is worth making without the trade.",
        ),
    ],
)
def test_a_freed_spot_without_a_pickup_says_why(found: Side, said: str) -> None:
    assert said in render_team(report(analysis(yours=found)))


def test_the_other_team_s_open_spots_are_theirs() -> None:
    theirs = side(team_name="Rival Squad", freed=1, open_before=5)

    assert "They have 5 open already" in render_team(report(analysis(theirs=theirs)))


def test_the_notes_say_how_the_league_counts_later_seasons() -> None:
    plain = notes_for(report(analysis()), COMMANDS)
    keeper = notes_for(report(analysis(), league(type=1)), COMMANDS)
    dynasty = notes_for(report(analysis(counts_later=True, later_cap=2), league(type=2)), COMMANDS)

    assert plain == list(NOTES)
    assert keeper[3] == KEEPER_NOTE
    assert dynasty[3] == dynasty_note(2)
    assert KEEPER_NOTE not in dynasty


def test_the_page_names_the_backtest_page_where_the_command_line_names_the_command() -> None:
    shown = notes_for(report(analysis()), WEB_APP)

    assert shown == [
        *NOTES[:-1],
        (
            "These figures are estimates. The Backtest page checks the projections behind them "
            "against past seasons, but not the trade percentages."
        ),
    ]


def test_the_dynasty_note_gives_the_cap_on_the_seasons_counted() -> None:
    assert "count up to" not in dynasty_note(None)
    assert dynasty_note(1).endswith("The later values count up to 1 season after this one.")
    assert dynasty_note(3).endswith("The later values count up to 3 seasons after this one.")


def test_the_text_ends_with_the_notes_and_the_credit() -> None:
    text = render_text(report(analysis()))

    assert text.startswith("Synthetic League (2026), week 15: Synthetic Squad\n")
    assert text.endswith(f"{NOTES[-1]}\n{ATTRIBUTION}")


def test_a_player_without_a_team_is_described_by_name() -> None:
    free = PlayerOutlook("7", "No Team", "WR")
    yours = side(gets=(Traded(free, None),))

    assert "  You get No Team (WR)." in render_team(report(analysis(yours=yours)))
