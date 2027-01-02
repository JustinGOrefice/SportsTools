from dataclasses import replace
from datetime import timedelta

from sportstools.bets.bankroll import HELPLINE
from sportstools.bets.steps import COMMANDS
from sportstools.exposure.report import (
    COMMAND_LINE,
    LEFT_OUT,
    NO_BETS,
    NO_GAMES,
    NOTES,
    PAGE,
    PLAYERS,
    notes,
    player_line,
    remarks,
    render_text,
    sections,
    survival_note,
)
from sportstools.exposure.tally import tally
from sportstools.lineup.matchup import Basis
from sportstools.lineup.matchup_report import NO_OPPONENT
from tests.exposure.builders import LATE, SCHEDULE, cutting, report, skipped, starter, team
from tests.exposure.test_tally import (
    CHIEFS_LEG,
    COLLEGE_LEG,
    DOLPHINS_LEG,
    HOOPS_LEG,
    QUINN,
    RUNNER,
    matched,
    prop,
    wager,
)
from tests.lineup.builders import KICKOFF

ATTRIBUTION = (
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess."
)
SOURCE_NOTE = "Projections assume the player plays."


def test_the_report_lists_each_game_the_players_twice_started_and_the_other_bets() -> None:
    teams = [
        team(
            "Alpha League",
            [
                starter("Quinn Backer", "KC", 19.5, position="QB"),
                starter("Shield", "KC", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
                starter("Wade Receiver", "MIA", 9.0),
            ],
            [
                starter("Rival Back", "KC", 12.0, position="RB"),
                starter("Rival End", "MIA", 14.0, position="TE"),
            ],
        ),
        team(
            "Beta League",
            [starter("Quinn Backer", "KC", 18.0, position="QB")],
            [starter("Twice", "MIA", 16.0)],
        ),
        skipped("Gamma League", NO_OPPONENT),
    ]
    bets = [
        wager(id=1),
        wager(
            id=2,
            event="Buffalo Bills at Miami Dolphins",
            kickoff=LATE,
            market="h2h",
            selection="Miami Dolphins",
            point=None,
            odds=150,
            stake=10,
            bonus_bet=True,
        ),
        wager(
            id=3,
            event="Parlay: Chiefs and Dolphins",
            market="parlay",
            selection="Chiefs ML + Dolphins ML",
            point=None,
            odds=250,
            stake=5,
        ),
        prop("Bench Runner", id=4, market="player_rush_yds", point=60.5, odds=-115, stake=10),
    ]

    text = render_text(tally(report(*teams), SCHEDULE, bets))

    assert text == "\n".join(
        [
            (
                "Exposure in week 15 of 2026: what rides on each game, as the lineups are set "
                "and the bets stand"
            ),
            "",
            "Open bets: 4, with $35.00 of your own money on them.",
            "",
            "Games still to finish",
            "  DAL at KC, Sun Dec 20, 1:00 PM EST",
            "    For you: 37.5 points to come",
            (
                "      Quinn Backer (QB, KC): 18.0 in Beta League (chance to win 27% to 92%) "
                "and 19.5 in Alpha League (chance to win 39% to 81%)"
            ),
            "      Shield (DEF, KC): no projection in Alpha League",
            "    Against you: 12.0 points to come",
            "      Rival Back (RB, KC): 12.0 in Alpha League (chance to win 81% to 39%)",
            "    Open bets: $30.00 of your own money, to win $26.88",
            "      #1 Kansas City Chiefs -6.5 -110 at FanDuel, $20.00",
            "      #4 Bench Runner Over 60.5 (player_rush_yds) -115 at FanDuel, $10.00",
            (
                "    Bets across more than one game: $5.00 of your own money, to win $12.50 if "
                "every leg wins"
            ),
            (
                "      #3 Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00, across DAL at "
                "KC and BUF at MIA"
            ),
            "  BUF at MIA, Sun Dec 20, 4:25 PM EST",
            "    For you: 9.0 points to come",
            "      Wade Receiver (WR, MIA): 9.0 in Alpha League (chance to win 39% to 81%)",
            "    Against you: 30.0 points to come",
            "      Twice (WR, MIA): 16.0 in Beta League (chance to win 92% to 27%)",
            "      Rival End (TE, MIA): 14.0 in Alpha League (chance to win 81% to 39%)",
            "    Open bets: $0.00 of your own money, to win $15.00",
            "      #2 Miami Dolphins moneyline +150 at FanDuel, $10.00 bonus bet",
            (
                "    Bets across more than one game: $5.00 of your own money, to win $12.50 if "
                "every leg wins"
            ),
            (
                "      #3 Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00, across DAL at "
                "KC and BUF at MIA"
            ),
            "",
            PLAYERS,
            (
                "  Quinn Backer (QB, KC): for you in Beta League (18.0; chance to win 27% to "
                "92%) and Alpha League (19.5; chance to win 39% to 81%)"
            ),
            (
                "  Bench Runner, in no lineup, in DAL at KC: 1 open bet on him (#4): $10.00 of "
                "your own money, to win $8.70"
            ),
            "",
            "Leagues left out",
            "  Gamma League: Sleeper lists no opponent for this team this week.",
            "",
            *NOTES,
            SOURCE_NOTE,
            ATTRIBUTION,
            HELPLINE,
        ]
    )


def test_a_game_on_now_and_a_player_for_and_against_you() -> None:
    now = KICKOFF + timedelta(hours=1)
    teams = [
        team(
            "Alpha League",
            [starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)],
            [starter("Shield", "DAL", 0.0, basis=Basis.UNPROJECTED, position="DEF")],
        ),
        team(
            "Beta League",
            [starter("Shield", "DAL", 0.0, basis=Basis.UNPROJECTED, position="DEF")],
            [],
        ),
        team("Gamma League", [], [starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)]),
    ]
    found = tally(report(*teams, now=now), SCHEDULE, None)

    (games, players) = sections(found, steps=COMMANDS)

    assert games[1][:3] == [
        "DAL at KC, on now",
        "  For you: 7.5 points to come",
        "    Playing (WR, KC): 4.2 scored and 7.5 to come in Alpha League",
    ]
    assert players == (
        PLAYERS,
        [
            (
                "Playing (WR, KC): for you in Alpha League (4.2 scored and 7.5 to come); "
                "against you in Gamma League (4.2 scored and 7.5 to come)"
            ),
            (
                "Shield (DEF, DAL): for you in Beta League (no projection); against you in "
                "Alpha League (no projection)"
            ),
        ],
    )


def test_three_leagues_are_listed_as_a_sentence_lists_them() -> None:
    teams = [
        team(name, [starter("Quinn", "KC", 10.0)], [])
        for name in ("Alpha League", "Beta League", "Gamma League")
    ]

    (player,) = tally(report(*teams), SCHEDULE, None).players

    assert player_line(player) == (
        "Quinn (WR, KC): for you in Alpha League (10.0), Beta League (10.0) and Gamma League (10.0)"
    )


def test_a_player_with_props_on_him() -> None:
    teams = [team("Alpha League", [starter("Quinn", "KC", 10.0)], [])]
    bets = [prop("Quinn", id=4), prop("Quinn", id=5, odds=150, stake=10, bonus_bet=True)]

    (player,) = tally(report(*teams), SCHEDULE, bets).players

    assert player_line(player) == (
        "Quinn (WR, KC): for you in Alpha League (10.0); 2 open bets on him (#4 and #5): "
        "$20.00 of your own money, to win $33.18"
    )


def test_a_parlay_is_marked_as_one_under_each_player_a_leg_is_on() -> None:
    teams = [team("Alpha League", [starter("Quinn Backer", "KC", 10.0)], [])]
    bets = [
        prop("Quinn Backer", id=1),
        matched(CHIEFS_LEG | QUINN, CHIEFS_LEG | RUNNER, id=2),
        matched(DOLPHINS_LEG, CHIEFS_LEG | QUINN, id=3, stake=5),
        prop("Bench Runner", id=4, stake=10),
        matched(CHIEFS_LEG | QUINN, HOOPS_LEG, id=5, bonus_bet=True),
    ]

    shown = dict(sections(tally(report(*teams), SCHEDULE, bets), steps=COMMANDS))

    assert shown[PLAYERS] == [
        (
            "Quinn Backer (WR, KC): for you in Alpha League (10.0); 1 open bet on him (#1): "
            "$20.00 of your own money, to win $18.18; 3 open parlays with a leg on him (#2, #3 "
            "and #5): $15.00 of your own money on all their legs, to win $62.50 if every leg wins"
        ),
        (
            "Bench Runner, in no lineup, in DAL at KC: 1 open bet on him (#4): $10.00 of your "
            "own money, to win $9.09; 1 open parlay with a leg on him (#2): $10.00 of your own "
            "money on all its legs, to win $25.00 if every leg wins"
        ),
    ]
    # With no bet on him alone, the parlay is all there is to say.
    (player,) = tally(report(*teams), SCHEDULE, bets[2:3]).players
    line = player_line(player)
    assert line == (
        "Quinn Backer (WR, KC): for you in Alpha League (10.0); 1 open parlay with a leg on him "
        "(#3): $5.00 of your own money on all its legs, to win $12.50 if every leg wins"
    )


def test_a_player_only_against_you_and_a_source_without_a_note() -> None:
    teams = [
        team(name, [], [starter("Rival", "KC", 10.0)]) for name in ("Alpha League", "Beta League")
    ]
    found = replace(tally(report(*teams), SCHEDULE, None), source_note="")

    (player,) = found.players

    assert player_line(player) == (
        "Rival (WR, KC): against you in Alpha League (10.0) and Beta League (10.0)"
    )
    shown = notes(found, COMMAND_LINE)
    assert shown == [*NOTES, ATTRIBUTION]


def test_in_a_league_that_cuts_a_team_each_week_the_chance_is_to_survive_the_cut() -> None:
    teams = [
        cutting(
            "Alpha League",
            [starter("Quinn", "KC", 10.0)],
            [starter("Rival", "KC", 12.0)],
            [starter("Other", "MIA", 11.0)],
        )
    ]
    found = replace(tally(report(*teams), SCHEDULE, None), source_note="")

    # No player is in two lineups, so the games are the only section.
    ((_, games),) = sections(found, steps=COMMANDS)

    assert games[1:] == [
        "  For you: 10.0 points to come",
        "    Quinn (WR, KC): 10.0 in Alpha League (chance to survive the cut 19% to 94%)",
    ]
    assert notes(found, COMMAND_LINE) == [*NOTES, survival_note(COMMAND_LINE), ATTRIBUTION]
    assert "as `matchups` counts it" in survival_note(COMMAND_LINE)
    assert "as the league's Matchup tab counts it" in survival_note(PAGE)


def test_the_page_names_its_tabs_and_forms_where_the_command_line_names_commands() -> None:
    found = replace(tally(report(), SCHEDULE, []), source_note="")

    shown = notes(found, PAGE)

    *page, attribution = shown
    assert attribution == ATTRIBUTION
    assert page[:3] == [
        (
            "Your lineups and your opponents' count as they are set now. Each league's Lineup "
            "tab may change yours."
        ),
        (
            "Each starter counts for the points he still has to score under that league's "
            "scoring: his projection, or in a game that is on, the share of it for the time "
            "left, as the league's Matchup tab counts it. A starter on a bye, ruled out or "
            "without an NFL team is left out, and so is a game that is over."
        ),
        (
            "A league is left out for the reason the league's Matchup tab gives, or because "
            "Sleeper did not give its matchups."
        ),
    ]
    assert page[3:-1] == list(NOTES[3:-1])
    # The Bets page's forms name a prop's player: two until its game kicks off, and Correct
    # bet at any time.
    assert page[-1] == (
        "A prop that names its player counts on him too when he starts in one of the week's "
        "lineups in the bet's game, matched by his full name. A prop on a player in no lineup "
        "is listed under his name as well as on its game. A parlay is listed the same way under "
        "each player one of its matched legs is on, once, with its money apart from the bets on "
        "him alone, since it is on every leg. On the Bets page, a prop logged without its "
        "player is given one as it is matched to its game, or with Name its player once it is, "
        "until its game kicks off. After that, Correct bet names the player."
    )


def test_with_nothing_to_come_and_no_bets_open_the_report_says_so() -> None:
    found = tally(report(skipped("Gamma League", NO_OPPONENT)), SCHEDULE, [])

    assert remarks(found) == [NO_GAMES, NO_BETS]
    assert sections(found, steps=COMMANDS) == [
        (LEFT_OUT, ["Gamma League: Sleeper lists no opponent for this team this week."])
    ]
    # With no bet open, the helpline is left to the bet log's own reports.
    shown = notes(found, COMMAND_LINE)
    assert shown == [*NOTES, SOURCE_NOTE, ATTRIBUTION]


def test_without_the_bet_log_the_bets_go_unmentioned() -> None:
    found = tally(report(team("Alpha League", [starter("Quinn", "KC", 10.0)], [])), SCHEDULE, None)

    assert remarks(found) == []
    assert "bets" not in render_text(found).split("\n\n")[1]


def test_a_parlay_says_how_many_of_its_legs_are_on_no_game_above() -> None:
    legs = {"selection": "Its legs", "leg_count": 2}
    bets = [
        matched(CHIEFS_LEG, HOOPS_LEG, id=1, **legs),
        matched(CHIEFS_LEG, DOLPHINS_LEG, HOOPS_LEG, COLLEGE_LEG, id=2, selection="Its legs"),
        matched(CHIEFS_LEG, id=3, **legs),
    ]

    text = render_text(tally(report(), SCHEDULE, bets))

    lines = [line.strip() for line in text.splitlines()]
    start = "Its legs (parlay) +250 at FanDuel, $10.00, across DAL at KC"
    assert lines[lines.index("DAL at KC, Sun Dec 20, 1:00 PM EST") :][1:5] == [
        (
            "Bets across more than one game: $30.00 of your own money, to win $75.00 if every "
            "leg wins"
        ),
        f"#1 {start} and 1 leg on no NFL game this week",
        f"#2 {start}, BUF at MIA and 2 legs on no NFL game this week",
        f"#3 {start} and 1 leg not matched to a game",
    ]
