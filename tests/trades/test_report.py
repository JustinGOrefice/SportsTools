"""The trade report's words, for made-up trades. Nothing here is real league data."""

from dataclasses import replace
from typing import Any

import pytest

from sportstools.lineup.playoffs import Out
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
    ended_line,
    ended_note,
    lead_lines,
    no_verdict,
    notes_for,
    render_team,
    render_text,
    side_heading,
    verdict_line,
    weights_line,
)
from sportstools.values.pick_report import TRADE_NOTES
from sportstools.values.picks import PickValue, RookiePick
from sportstools.values.report import UNSIGNED_NOTE, estimates_note
from sportstools.values.worth import Ended, PlayerValue
from sportstools.waivers.targets import MARGIN_BASIS, Target
from tests.lineup.builders import player, team_lineup

GIVEN = player("Rush Carrier", "RB", 10.0, team="DAL")
GOT = player("Wire Wonder", "WR", 14.0, team="DET")
BENCHED = player("Flex Option", "WR", 7.0, team="GB", injury_status="Questionable")

THEIR_FIRST = PickValue(RookiePick(2027, 1, 3, "Third Team", 2), 56.2, 10.1, 223.5)
EXPECTED = RookiePick(2028, 2, 1, "Synthetic Squad", 1, place=1, expected=True)
OWN_SECOND = PickValue(EXPECTED, 9.1, 9.1, 9.1)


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
    ("others", "line"),
    [
        ((), "Not valued: Cut Man (WR), with no NFL team."),
        (
            (player("Mystery Man", "WR", None, team="NYJ"),),
            (
                "Not valued: Cut Man (WR) and Mystery Man (WR, NYJ), with no NFL team, no "
                "projection or no slot to start in."
            ),
        ),
        # Sleeper's list does not have him, so nothing is known of his team.
        (
            (PlayerOutlook("999", "Unknown player 999"),),
            (
                "Not valued: Cut Man (WR) and Unknown player 999, with no NFL team, no "
                "projection or no slot to start in."
            ),
        ),
    ],
)
def test_a_traded_player_with_no_nfl_team_is_said_to_have_none(
    others: tuple[PlayerOutlook, ...], line: str
) -> None:
    cut = player("Cut Man", "WR", None, team=None)
    gives = tuple(Traded(outlook, None) for outlook in (cut, *others))

    found = render_team(report(analysis(yours=side(gives=gives))))

    assert found.splitlines()[-1] == f"    {line}"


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
            "Worth making for the seasons after this one: it adds at least 60 points this "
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
            "Not worth making: it costs at least 60 points this season and after it together.",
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
            "season makes up for them by less than 60.",
        ),
        (
            side(Verdict.CLOSE, gain=0.0, chance=0.5, weeks=()),
            "Too close to call: no week of this season is left to count it in.",
        ),
    ],
)
def test_the_verdict_says_why(found: Side, line: str) -> None:
    assert verdict_line(analysis(yours=found)) == line


def test_with_no_week_left_a_dynasty_trade_says_what_it_adds_after_this_season() -> None:
    found = side(Verdict.CLOSE, gain=0.0, chance=0.5, weeks=(), later=5.0)

    assert verdict_line(analysis(yours=found, counts_later=True)) == (
        "Too close to call: no week of this season is left, and it adds less than 60 after it."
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


def test_with_no_week_left_a_drop_is_not_chosen_for_want_of_a_later_value() -> None:
    """A player in the trade has played in the dynasty league's last week, so nobody's
    projection is looked at."""
    found = analysis(
        weeks=(), played=17, counts_later=True, yours=side(weeks=(), undropped=1, later=20.0)
    )

    text = render_team(report(found, league(type=2)))

    assert "nobody else on the team can be judged: each has no value here." in text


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


OVER = Ended(2026, 18)
UNSIGNED = replace(GOT, team=None, unsigned=True)


def after_season(**fields: Any) -> TradeAnalysis:
    """A dynasty league's trade once its season is over: only the later values count."""
    given = Traded(GIVEN, PlayerValue(GIVEN, 0.0, 0, 0.0, 10.0, later=60.0))
    got = Traded(GOT, PlayerValue(GOT, 0.0, 0, 0.0, 14.0, later=80.0))
    nothing: dict[str, Any] = {"weeks": (), "gain": 0.0, "chance": 0.5}
    yours = side(gives=(given,), gets=(got,), later=20.0, **nothing)
    theirs = side(
        Verdict.DECLINE,
        team_name="Rival Squad",
        gives=(got,),
        gets=(given,),
        later=-20.0,
        **nothing,
    )
    found: dict[str, Any] = {"weeks": (), "yours": yours, "theirs": theirs, "counts_later": True}
    found |= fields
    # The season is over for both teams.
    over = {whose: replace(found[whose], ended=OVER) for whose in ("yours", "theirs")}
    return analysis(**(found | over))


def after_report(found: TradeAnalysis) -> TradeReport:
    return replace(report(found, league(type=2)), week=None)


def test_after_the_season_a_trade_says_which_seasons_it_counts() -> None:
    text = render_text(after_report(after_season()))

    assert text.splitlines() == [
        "Synthetic League (2026): Synthetic Squad",
        "  A trade with Rival Squad, counted over the seasons from 2027 on.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get Wire Wonder (WR, DET).",
        "  Worth making: it adds at least 60 points over the seasons from 2027 on.",
        "",
        "  For you: +20.0 points.",
        "  For Rival Squad: -20.0 points. By these projections it costs them.",
        "",
        "  Value above a replacement player                    Later",
        "    Give   Rush Carrier (RB, DAL)                     +60.0",
        "    Get    Wire Wonder (WR, DET)                      +80.0",
        "    In all you give +60.0 and get +80.0, a difference of +20.0.",
        "",
        ended_note(OVER, None),
        (
            "Rookie picks count only in a dynasty league, and waiver budget that changes hands "
            "is not counted."
        ),
        estimates_note(COMMANDS),
        ATTRIBUTION,
    ]


@pytest.mark.parametrize(
    ("verdict", "cap", "line"),
    [
        (
            Verdict.MAKE,
            1,
            "Worth making: it adds at least 60 points over the 2027 season.",
        ),
        (
            Verdict.DECLINE,
            None,
            "Not worth making: it costs at least 60 points over the seasons from 2027 on.",
        ),
        (
            Verdict.CLOSE,
            2,
            "Too close to call: it adds or costs less than 60 points over the 2027 to 2028 "
            "seasons.",
        ),
    ],
)
def test_the_verdict_after_the_season(verdict: Verdict, cap: int | None, line: str) -> None:
    found = after_season(yours=side(verdict, weeks=(), later=1.0), later_cap=cap)

    assert verdict_line(found) == line


def test_after_the_season_a_drop_and_a_freed_spot_are_said() -> None:
    dropped = player("Last Man", "WR", 3.0, team="DAL")
    yours = side(weeks=(), later=20.0, drops=(Drop(dropped, 0.0, 7.5),), undropped=1)
    theirs = side(team_name="Rival Squad", weeks=(), freed=2)

    text = render_team(after_report(after_season(yours=yours, theirs=theirs)))

    assert (
        "    - Drop Last Man (WR, DAL) to make room. Losing him costs 7.5 points, which the "
        "figures count; nobody costs less."
    ) in text
    assert "nobody else on the team can be judged: each has no value here." in text
    assert (
        "    - The trade frees 2 roster spots, which the figures count as nothing: room for a "
        "rookie or a free agent."
    ) in text


def test_a_drop_worth_nothing_after_the_season_costs_nothing() -> None:
    dropped = player("Last Man", "WR", 3.0, team="DAL")
    yours = side(weeks=(), drops=(Drop(dropped, 0.0, 0.0),))

    text = render_team(after_report(after_season(yours=yours)))

    assert "Losing him costs nothing, which the figures count; nobody costs less." in text


def test_a_player_with_no_nfl_team_is_marked_and_explained() -> None:
    got = Traded(UNSIGNED, PlayerValue(UNSIGNED, 0.0, 0, 0.0, 14.0, later=80.0))
    found = after_report(after_season(yours=side(gets=(got,), weeks=(), later=20.0)))

    assert "  You get Wire Wonder (WR) [Unsigned]." in render_team(found)
    assert notes_for(found, COMMANDS)[1] == UNSIGNED_NOTE
    assert UNSIGNED_NOTE not in notes_for(after_report(after_season()), COMMANDS)


def test_before_the_season_the_unsigned_are_explained_among_the_usual_notes() -> None:
    drop = Drop(UNSIGNED, 2.0, 5.0)
    found = analysis(yours=side(drops=(drop,)), counts_later=True)

    shown = notes_for(report(found, league(type=2)), COMMANDS)

    assert shown == [*NOTES[:3], dynasty_note(None), UNSIGNED_NOTE, *NOTES[3:]]


def test_after_the_season_a_player_with_no_value_says_why() -> None:
    rookie = Traded(player("New Signing", "WR", None), None)
    found = after_season(yours=side(gets=(rookie,), weeks=(), later=-60.0))

    assert (
        "    Not valued: New Signing (WR, KC), with no games to go by, no slot to start in, or "
        "no NFL team and no game in 2026."
    ) in render_team(after_report(found))


def test_the_page_says_which_seasons_a_trade_counts_before_one_is_asked_about() -> None:
    assert ended_line(OVER) == (
        "This league's 2026 season is over, so a trade counts the seasons from 2027 on."
    )


def test_a_trade_names_its_picks_after_its_players_and_values_them() -> None:
    later = PlayerValue(GIVEN, 10.0, 1, 0.0, later=100.0)
    yours = side(
        gives=(Traded(GIVEN, later),),
        gives_picks=(OWN_SECOND,),
        gets_picks=(THEIR_FIRST,),
        later=-52.9,
        verdict=Verdict.DECLINE,
    )

    lines = render_team(report(analysis(yours=yours, counts_later=True))).splitlines()

    assert lines[2:4] == [
        "  You give Rush Carrier (RB, DAL) and the 2028 2nd (as 2.01).",
        "  You get Wire Wonder (WR, DET) and the 2027 1st from Third Team.",
    ]
    assert lines[-7:] == [
        "  Value above a replacement player                    Value    Later    Total",
        "    Give   Rush Carrier (RB, DAL)                     +10.0   +100.0   +110.0",
        "    Give   2028 2nd (as 2.01)                             -     +9.1     +9.1",
        "    Get    Wire Wonder (WR, DET)                      +14.0        -    +14.0",
        "    Get    2027 1st from Third Team                       -    +56.2    +56.2",
        "    In all you give +119.1 and get +70.2, a difference of -48.9.",
        (
            "    A round 1 pick counts the average over its round, from +10.1 to +223.5 by where "
            "it falls."
        ),
    ]


def test_a_trade_of_picks_alone_names_no_player() -> None:
    fields: dict[str, Any] = {"gives": (), "gets": (), "weeks": (), "gain": 0.0, "chance": 0.5}
    yours = side(gives_picks=(OWN_SECOND,), gets_picks=(THEIR_FIRST,), later=47.1, **fields)

    text = render_team(report(analysis(yours=yours, counts_later=True)))

    assert "  You give the 2028 2nd (as 2.01).\n" in text
    assert "  You get the 2027 1st from Third Team.\n" in text
    assert "    In all you give +9.1 and get +56.2, a difference of +47.1.\n" in text


def test_after_the_season_a_pick_has_only_its_later_value() -> None:
    found = after_season()
    yours = replace(found.yours, gets_picks=(THEIR_FIRST,))

    lines = render_team(after_report(replace(found, yours=yours))).splitlines()

    assert lines[-5:-1] == [
        "    Give   Rush Carrier (RB, DAL)                     +60.0",
        "    Get    Wire Wonder (WR, DET)                      +80.0",
        "    Get    2027 1st from Third Team                   +56.2",
        "    In all you give +60.0 and get +136.2, a difference of +76.2.",
    ]


def test_a_close_trade_with_a_pick_says_the_pick_is_not_enough() -> None:
    """A pick joins no lineup, so that none changes is not why alone."""
    idle = week(0.0, joins=(), leaves=())
    close = side(Verdict.CLOSE, weeks=(idle,), gain=0.0, chance=0.5)

    beside = replace(close, gets_picks=(OWN_SECOND,))

    assert verdict_line(analysis(yours=close, counts_later=True)) == (
        "Too close to call: it changes none of your best lineups."
    )
    assert verdict_line(analysis(yours=beside, counts_later=True)) == (
        "Too close to call: it changes none of your best lineups, and adds or costs less than 60 "
        "points after this season."
    )


def test_what_a_pick_counts_is_explained_only_beside_one() -> None:
    dynasty = league(type=2)
    found = analysis(counts_later=True)
    beside = replace(found, yours=replace(found.yours, gets_picks=(THEIR_FIRST,)))
    over = after_season()
    over_beside = replace(over, yours=replace(over.yours, gives_picks=(OWN_SECOND,)))

    plain = notes_for(report(found, dynasty), COMMANDS)
    with_pick = notes_for(report(beside, dynasty), COMMANDS)

    assert [note for note in with_pick if note not in plain] == list(TRADE_NOTES)
    assert [note for note in with_pick if note not in TRADE_NOTES] == plain
    for note in TRADE_NOTES:
        assert note not in notes_for(after_report(over), COMMANDS)
        assert note in notes_for(after_report(over_beside), COMMANDS)


def test_the_reasons_say_what_cover_adds_or_costs() -> None:
    yours = side(weeks=(week(4.0), week(0.0, 16, joins=(), leaves=(), cover=-0.6)), gain=3.4)
    theirs = side(
        Verdict.DECLINE,
        team_name="Rival Squad",
        weeks=(week(-4.0), week(0.0, 16, joins=(), leaves=(), cover=0.3)),
        gain=-3.7,
        chance=0.29,
    )
    found = analysis(weeks=(15, 16), this_week=15, yours=yours, theirs=theirs)

    text = render_text(report(found))

    assert (
        "    - Cover for injuries (-0.6): after the trade your lineups are expected to lose 0.6 "
        "points more over these weeks to starters who miss a game after this week, at the "
        "chance that one does: 6% a game. The figures count it."
    ) in text
    assert (
        "    - Cover for injuries (+0.3): after the trade their lineups are expected to lose 0.3 "
        "points less"
    ) in text


def test_cover_too_small_to_round_to_a_tenth_is_not_said() -> None:
    yours = side(weeks=(week(4.0), week(0.0, 16, joins=(), leaves=(), cover=0.04)))
    found = analysis(weeks=(15, 16), this_week=15, yours=yours)

    assert "Cover for injuries" not in render_text(report(found))


def test_cover_counts_from_the_week_the_trade_is_counted_from_when_this_week_is_unknown() -> None:
    yours = side(weeks=(week(0.0, 16, joins=(), leaves=(), cover=-1.0), week(0.0, 17, cover=0.0)))
    found = analysis(weeks=(16, 17), yours=yours)

    # Without the week of the injury report, the first week counted stands in for it.
    assert "at the chance that one does: 6% a game." in render_text(report(found))


def test_a_league_that_cuts_a_team_each_week_says_how_each_team_s_weeks_count() -> None:
    weights = ({15: 1.0, 16: 0.82, 17: 0.61}, {15: 1.0, 16: 0.7, 17: 0.4})
    found = analysis(weeks=(15, 16, 17), weights=weights)
    line = (
        "Each week after week 15 counts at each team's chance to still be in then: yours from "
        "82% in week 16 to 61% in week 17, Rival Squad's from 70% to 40%. A trade's own effect "
        "on either team's chance to survive is not counted."
    )

    assert weights_line(found) == line
    assert lead_lines(report(found))[-1] == line
    assert f"  You get Wire Wonder (WR, DET).\n  {line}\n" in render_team(report(found))
    one = analysis(weeks=(15, 16), weights=({15: 1.0, 16: 0.82}, {15: 1.0, 16: 0.7}))
    assert weights_line(one) == (
        "Each week after week 15 counts at each team's chance to still be in then: yours 82% in "
        "week 16, Rival Squad's 70%. A trade's own effect on either team's chance to survive is "
        "not counted."
    )


def test_a_league_that_cuts_a_team_each_week_says_a_value_is_what_he_is_worth_to_you() -> None:
    """The values count your team's chance to still be in, so a value is not the same for
    every team in such a league."""
    any_team = "what he is worth to any team in the league, whatever its roster."
    this_week = (
        "This week counts in a player's value until his game kicks off, and not after. One who is "
        "ruled out is set against the replacement player only from the first week he may play."
    )
    to_you = (
        "Value is a player's expected points over the weeks shown above a replacement "
        "player's, as `sportstools values` gives it: what he is worth to your team, whatever "
        "its roster, with each week after the next cut's at your team's chance to still be in "
        "then. The trade's points are what the players are worth to these two teams, each at "
        f"its own chance. {this_week}"
    )
    weights = ({15: 1.0, 16: 0.82}, {15: 1.0, 16: 0.7})

    weighted = notes_for(report(analysis(weeks=(15, 16), weights=weights)), COMMANDS)
    plain = notes_for(report(analysis(weeks=(15, 16))), COMMANDS)
    full = notes_for(report(analysis(weights=({15: 1.0}, {15: 1.0}))), COMMANDS)

    # In the place the note on any team's value has elsewhere.
    place = [index for index, note in enumerate(plain) if any_team in note]
    assert place == [weighted.index(to_you)]
    assert not any(any_team in note for note in weighted)
    for notes in (plain, full):
        assert any(any_team in note and note.endswith(this_week) for note in notes)
        assert to_you not in notes


def test_no_line_on_each_team_s_chance_without_a_week_after_the_next_cut() -> None:
    assert weights_line(analysis()) is None
    assert weights_line(analysis(weights=({15: 1.0}, {15: 1.0}))) is None
    assert weights_line(analysis(weights=({}, {}))) is None
    assert len(lead_lines(report(analysis()))) == 3


def test_a_week_that_counts_for_less_says_what_it_counts_for() -> None:
    yours = side(weeks=(week(4.0), week(3.0, 16, weight=0.5), week(2.0, 17, weight=0.99)))

    text = render_team(report(analysis(weeks=(15, 16, 17), yours=yours)))

    assert "    - Week 15: +4.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).\n" in text
    assert (
        "    - Week 16: +3.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL). At the 50% "
        "chance your team is still in then, it counts +1.5.\n"
    ) in text
    # +2.0 at 99% rounds to +2.0 still, so nothing is added.
    assert "    - Week 17: +2.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).\n" in text


# While the season goes on, the weeks that count nothing for a team, and a team for which none
# left does.
OUT = Ended(2026, 15, Out.PLACES)
YOUR_BYE = (
    "Your team has no game in week 15 of the league's playoffs, so nothing the trade does then "
    "counts for you."
)
YOU_ARE_OUT = (
    "Your team can no longer play for first, second or third place, so only what a trade adds "
    "in the seasons from 2027 on counts for you."
)
THEY_ARE_OUT = (
    "Rival Squad can no longer play for first, second or third place, so only what a trade adds "
    "in the seasons from 2027 on counts for them."
)


def rival(**fields: Any) -> Side:
    return side(Verdict.DECLINE, team_name="Rival Squad", gain=-4.0, chance=0.29, **fields)


def test_a_week_that_counts_nothing_for_a_team_is_said_with_why() -> None:
    yours = side(weeks=(week(4.0, 16),), idle=(15,))
    both = rival(weeks=(week(-4.0, 16),), idle=(15,))

    one = lead_lines(report(analysis(weeks=(15, 16), yours=yours)))
    two = lead_lines(report(analysis(weeks=(16,), yours=yours, theirs=both)))
    other = lead_lines(report(analysis(weeks=(15, 16), theirs=rival(idle=(15, 16)))))

    assert one[0] == "A trade with Rival Squad, counted over weeks 15 to 16."
    assert one[3:] == [YOUR_BYE]
    assert two[0] == "A trade with Rival Squad, counted over week 16."
    assert two[3:] == [
        YOUR_BYE,
        (
            "Rival Squad has no game in week 15 of the league's playoffs, so nothing the trade "
            "does then counts for them."
        ),
    ]
    assert other[3:] == [
        (
            "Rival Squad has no game in weeks 15 and 16 of the league's playoffs, so nothing the "
            "trade does then counts for them."
        )
    ]


def test_a_week_between_two_that_counts_for_neither_team_is_left_out_by_name() -> None:
    weeks = (week(4.0, 14), week(4.0, 16), week(4.0, 17))
    yours, theirs = side(weeks=weeks, idle=(15,)), rival(weeks=weeks, idle=(15,))

    both = lead_lines(report(analysis(weeks=(14, 16, 17), yours=yours, theirs=theirs)))
    one = lead_lines(report(analysis(weeks=(14, 15, 16, 17), yours=yours)))

    assert both[0] == "A trade with Rival Squad, counted over weeks 14, 16 and 17."
    assert one[0] == "A trade with Rival Squad, counted over weeks 14 to 17."


def test_cover_is_said_over_the_weeks_that_count_for_each_team() -> None:
    quiet: dict[str, Any] = {"joins": (), "leaves": ()}
    later = (week(0.0, 17, cover=-0.6, **quiet), week(0.0, 18, cover=-0.4, **quiet))
    yours = side(weeks=later, idle=(15, 16))
    theirs = rival(weeks=(week(0.0, 16, cover=0.5, **quiet), *later))
    found = analysis(weeks=(16, 17, 18), this_week=15, yours=yours, theirs=theirs)

    lines = render_team(report(found)).splitlines()

    cover = [line.split("that one does: ")[1] for line in lines if "Cover for injuries" in line]
    assert cover == [
        "9% in week 17, rising to 11% by week 18. The figures count it.",
        "6% in week 16, rising to 11% by week 18. The figures count it.",
    ]


def test_a_trade_that_changes_no_lineup_that_counts_does_not_speak_of_the_others() -> None:
    same: dict[str, Any] = {"weeks": (week(0.0, 16, joins=(), leaves=()),), "gain": 0.0}

    idle = verdict_line(analysis(yours=side(Verdict.CLOSE, idle=(15,), **same)))
    plain = verdict_line(analysis(yours=side(Verdict.CLOSE, **same)))

    assert idle == (
        "Too close to call: it changes none of your best lineups in the weeks that count for you."
    )
    assert plain == "Too close to call: it changes none of your best lineups."


def one_out(*, yours: bool) -> TradeAnalysis:
    """A dynasty league's trade between a team that is out and one that is not."""
    given = Traded(GIVEN, PlayerValue(GIVEN, 0.0, 0, 0.0, 10.0, later=60.0))
    got = Traded(GOT, PlayerValue(GOT, 0.0, 0, 0.0, 14.0, later=130.0))
    out: dict[str, Any] = {"weeks": (), "gain": 0.0, "chance": 0.5, "ended": OUT}
    mine: dict[str, Any] = {"gives": (given,), "gets": (got,), "later": 70.0}
    if yours:
        return analysis(yours=side(**mine | out), theirs=rival(later=-70.0), counts_later=True)
    theirs = side(Verdict.DECLINE, team_name="Rival Squad", later=-70.0, **out)
    return analysis(yours=side(**mine), theirs=theirs, counts_later=True)


def test_a_trade_for_a_dynasty_team_that_is_out_is_judged_on_the_seasons_to_come() -> None:
    found = report(one_out(yours=True), league(type=2))

    lines = render_team(found).splitlines()

    assert lines == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        "  A trade with Rival Squad, counted over week 15.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get Wire Wonder (WR, DET).",
        f"  {YOU_ARE_OUT}",
        "  Worth making: it adds at least 60 points over the seasons from 2027 on.",
        "",
        "  For you: +70.0 points after this season.",
        (
            "  For Rival Squad: -4.0 points, 29% to add points; -70.0 after this season. By "
            "these projections it costs them."
        ),
        "    - Week 15: +4.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).",
        "",
        "  Value above a replacement player                    Later",
        "    Give   Rush Carrier (RB, DAL)                     +60.0",
        "    Get    Wire Wonder (WR, DET)                     +130.0",
        "    In all you give +60.0 and get +130.0, a difference of +70.0.",
    ]


def test_a_trade_with_a_dynasty_team_that_is_out_keeps_your_side_as_it_is() -> None:
    found = one_out(yours=False)

    lead, verdict = lead_lines(report(found)), verdict_line(found)
    heading = side_heading(found, yours=False)

    assert lead[3:] == [THEY_ARE_OUT]
    assert verdict == "Worth making: it clearly adds points to your lineups."
    assert heading == (
        "For Rival Squad: -70.0 points after this season. By these projections it costs them."
    )


def test_a_trade_between_two_teams_that_are_out_counts_no_week() -> None:
    found = one_out(yours=True)
    theirs = one_out(yours=False).theirs
    both = report(replace(found, weeks=(), theirs=theirs), league(type=2))

    lead, notes = lead_lines(both), notes_for(both, COMMANDS)

    assert lead[0] == "A trade with Rival Squad, counted over the seasons from 2027 on."
    assert lead[3:] == [YOU_ARE_OUT, THEY_ARE_OUT]
    left_out = NOTES[-2]
    estimates = estimates_note(COMMANDS)
    how = ended_note(OUT, None)
    assert notes == [how, left_out, estimates]


def test_the_notes_say_how_a_dynasty_team_that_is_out_is_judged() -> None:
    usual, dynasty, out = list(NOTES), dynasty_note(None), ended_note(OUT, None)

    yours = notes_for(report(one_out(yours=True), league(type=2)), COMMANDS)
    theirs = notes_for(report(one_out(yours=False), league(type=2)), COMMANDS)

    # A value this season is shown only where your team still counts one.
    assert yours == [*usual[:3], dynasty, out, *usual[4:]]
    assert theirs == [*usual[:3], dynasty, out, *usual[3:]]
    assert out == (
        "For a team in a dynasty league that can no longer play for first, second or third "
        "place, a trade's points are what the players and any rookie picks are worth in the "
        "seasons from 2027 on, from `sportstools values`: those got, less those given and "
        "dropped. Nothing of its lineup is in them. A trade is worth making for it when it adds "
        f"at least 60 points, {MARGIN_BASIS}. If it is left with more players than its roster "
        "holds it drops the one worth least then, never one whose game this week has started, "
        "and a roster spot the trade frees counts for nothing."
    )


def test_a_value_in_the_weeks_that_count_for_you_is_what_he_is_worth_to_you() -> None:
    yours = side(weeks=(week(4.0, 16),), idle=(15,))
    found = report(analysis(weeks=(15, 16), yours=yours))

    notes = notes_for(found, COMMANDS)

    assert [*notes[:3], *notes[4:]] == [*NOTES[:3], *NOTES[4:]]
    assert notes[3] == (
        "Value is a player's expected points over the weeks that count for your team above a "
        "replacement player's, as `sportstools values` gives it: what he is worth to your team, "
        "whatever its roster. The trade's points are what the players are worth to these two "
        "teams, each over the weeks that count for it."
    )


def test_drops_and_freed_spots_of_a_team_that_is_out_count_the_seasons_to_come() -> None:
    dropped = player("Last Man", "WR", 3.0, team="DAL")
    out: dict[str, Any] = {"weeks": (), "gain": 0.0, "chance": 0.5, "ended": OUT}
    yours = side(later=20.0, drops=(Drop(dropped, 0.0, 7.5),), undropped=1, **out)
    theirs = side(Verdict.CLOSE, team_name="Rival Squad", freed=1, **out)

    mine = render_team(report(analysis(yours=yours, counts_later=True)))
    others = render_team(report(analysis(theirs=theirs, counts_later=True)))

    drop = "Losing him costs 7.5 points, which the figures count; nobody costs less."
    assert drop in mine
    assert "can be judged: each has no value here or has played this week." in mine
    freed = (
        "    - The trade frees a roster spot, which the figures count as nothing: room for a "
        "rookie or a free agent."
    )
    assert freed in others


def test_a_trade_outside_a_dynasty_league_says_nothing_counts_for_a_team_that_is_out() -> None:
    theirs = side(Verdict.CLOSE, team_name="Rival Squad", weeks=(), gain=0.0, chance=0.5, ended=OUT)

    lines = render_team(report(analysis(theirs=theirs))).splitlines()

    assert lines[4:10] == [
        (
            "  Rival Squad can no longer play for first, second or third place, so nothing a "
            "trade does counts for them."
        ),
        "  Worth making: it clearly adds points to your lineups.",
        "",
        "  For you: +4.0 points, 71% to add points.",
        "    - Week 15: +4.0. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL).",
        "  For Rival Squad: nothing that counts.",
    ]


def test_the_page_says_what_a_trade_counts_for_a_team_that_is_out() -> None:
    line = ended_line(OUT)
    refused = no_verdict(Out.PLAYOFFS)

    assert line == YOU_ARE_OUT
    assert refused == (
        "Your team can no longer make the playoffs, so what a trade adds this season is not "
        "counted, and it gets no verdict."
    )
