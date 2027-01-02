from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sportstools.lineup.alerts import (
    BEST_BALL,
    GAME_UNREAD,
    GUILLOTINE_CAPPED,
    LISTED_COMPLETE,
    LOCKED,
    NO_GAME,
    NO_PLAYERS,
    NO_PLAYOFFS_OVER,
    NO_TEAM,
    NOTHING_TO_FIX,
    UNKNOWN_END_OVER,
    AlertReport,
    GameWeek,
    Problem,
    TeamAlerts,
    find_alerts,
    guillotine_over,
    has_lineup_players,
    in_playoffs,
    league_over,
    no_game,
    remark,
    render_text,
    season_over,
    team_alerts,
    why_empty,
    why_over,
)
from sportstools.lineup.guillotine import CUT
from sportstools.projections.models import Game, Schedule
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup, LineupSlot, TeamLineup
from sportstools.sleeper.models import TWO_WEEK_FINAL, League, Matchup
from tests.fakes import guillotine_json, league_json
from tests.lineup.builders import BEFORE, KICKOFF, player, team_lineup
from tests.lineup.test_guillotine import rosters

EARLY = KICKOFF - timedelta(hours=3)
SCHEDULE = Schedule(
    [
        Game(2026, 15, "KC", "DAL", kickoff=KICKOFF),
        Game(2026, 15, "GB", "DET", kickoff=EARLY),
        Game(2026, 15, "MIA", "BUF", kickoff=None),
    ]
)
WEEK = GameWeek(SCHEDULE, 2026, 15, BEFORE)


@pytest.mark.parametrize(
    ("now", "found"),
    [
        (EARLY - timedelta(days=1), EARLY),
        (EARLY - timedelta(seconds=1), EARLY),
        # A game at its kickoff has started.
        (EARLY, KICKOFF),
        # The game left has no time.
        (KICKOFF, None),
    ],
)
def test_the_next_kickoff_is_the_week_s_own(now: datetime, found: datetime | None) -> None:
    others = [Game(2026, 16, "KC", "DAL", kickoff=EARLY + timedelta(hours=1))]
    others.append(replace(others[0], season=2025, week=15))

    week = GameWeek(Schedule([*others, *SCHEDULE.games]), 2026, 15, now)

    assert week.next_kickoff() == found


def problems(lineup: TeamLineup, context: GameWeek = WEEK) -> list[tuple[str, Problem, str]]:
    return [(alert.slot, alert.problem, alert.message) for alert in find_alerts(lineup, context)]


def test_a_healthy_lineup_has_no_alerts() -> None:
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0)), ("RB", player("Rush", "RB", 9.0))])

    assert find_alerts(lineup, WEEK) == ()


def test_each_kind_of_problem_is_named() -> None:
    lineup = team_lineup(
        [
            ("QB", None),
            ("RB", player("Rest", "RB", 9.0, team="SEA")),
            ("RB", player("Hurt", "RB", 9.0, injury_status="Out")),
            ("WR", player("Maybe", "WR", 9.0, injury_status="Questionable")),
            ("WR", player("Cut", "WR", 9.0, team=None)),
            ("TE", player("Ghost", None, None, team=None)),
            ("K", player("Doubt", "K", 9.0, injury_status="Doubtful", team="MIA")),
        ]
    )

    assert problems(lineup) == [
        ("QB", Problem.EMPTY, "Nobody starts here."),
        ("RB", Problem.BYE, "Rest is on a bye: SEA has no game this week."),
        (
            "RB",
            Problem.OUT,
            "Hurt is listed Out. His game kicks off Sun Dec 20, 6:00 PM UTC.",
        ),
        (
            "WR",
            Problem.QUESTIONABLE,
            "Maybe is listed Questionable: check that he is active before kickoff. "
            "His game kicks off Sun Dec 20, 6:00 PM UTC.",
        ),
        ("WR", Problem.NO_TEAM, "Cut has no NFL team, so he will not score."),
        ("TE", Problem.UNKNOWN, "Sleeper's player list has no player Ghost."),
        # Without a kickoff time the sentence stops at the status.
        ("K", Problem.OUT, "Doubt is listed Doubtful."),
    ]


@pytest.mark.parametrize("status", ["IR", "sus", "PUP", "NA"])
def test_every_status_the_engine_rules_out_scores_nothing(status: str) -> None:
    lineup = team_lineup([("RB", player("Hurt", "RB", 9.0, injury_status=status))])

    [alert] = find_alerts(lineup, WEEK)
    assert alert.problem is Problem.OUT
    assert alert.certain


def test_a_questionable_starter_is_only_a_warning() -> None:
    lineup = team_lineup([("WR", player("Maybe", "WR", 9.0, injury_status="Questionable"))])

    [alert] = find_alerts(lineup, WEEK)
    assert not alert.certain


@pytest.mark.parametrize("status", ["Out", "Doubtful"])
def test_out_and_doubtful_are_only_a_warning_for_a_later_week(status: str) -> None:
    lineup = team_lineup(
        [
            ("RB", player("Hurt", "RB", 9.0, injury_status=status)),
            ("WR", player("Gone", "WR", 9.0, injury_status="IR")),
        ],
        bench=[
            player("Back", "RB", 5.0, injury_status=status),
            player("Long", "RB", 5.0, injury_status="IR"),
        ],
    )
    # One game of week 14 has no score in the schedule, and week 15 is the next to be played.
    games = [
        Game(2026, 14, "KC", "DAL", played=False),
        *SCHEDULE.games,
        Game(2026, 16, "KC", "DAL"),
    ]
    this_week = GameWeek(Schedule(games), 2026, 15, BEFORE, current=15)

    now, _ = find_alerts(lineup, this_week)
    hurt, gone = find_alerts(lineup, replace(this_week, week=16))

    assert (now.problem, now.options) == (Problem.OUT, ())
    assert not hurt.certain
    assert hurt.message == f"Hurt is listed {status}: check that he is active before kickoff."
    # A bench player with the same status can be started then too, and one on injured reserve
    # cannot.
    assert [option.name for option in hurt.options] == ["Back"]
    assert gone.problem is Problem.OUT


def test_a_starter_whose_game_has_kicked_off_is_not_checked() -> None:
    lineup = team_lineup(
        [
            ("WR", player("Early", "WR", 9.0, team="GB", injury_status="Out")),
            ("RB", player("Late", "RB", 9.0, injury_status="Out")),
        ]
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY)

    assert [slot for slot, _, _ in problems(lineup, after_early)] == ["RB"]


@pytest.mark.parametrize("points", [18.4, -0.6])
@pytest.mark.parametrize(
    "starter",
    [
        player("Cut", "WR", 9.0, team=None),
        # Another NFL team has signed him since, and it has no game this week, or one to come.
        player("Cut", "WR", 9.0, team="SEA"),
        player("Cut", "WR", 9.0, team="DAL", injury_status="Out"),
        player("Cut", "WR", 9.0, team="DAL", injury_status="Questionable"),
        player("Cut", None, None, team=None),
    ],
)
def test_a_starter_let_go_after_his_game_is_not_checked(
    starter: PlayerOutlook, points: float
) -> None:
    """Sleeper has points for him, so he has played: his slot is locked and they count."""
    lineup = team_lineup([("WR", starter), ("RB", None)], bench=[player("Spare", "WR", 5.0)])
    hours_on = GameWeek(SCHEDULE, 2026, 15, EARLY + timedelta(hours=2))
    side = Matchup(roster_id=1, matchup_id=3, players_points={"Cut": points, "Spare": 0.0})

    team = team_alerts(entry(lineup), side, hours_on)

    assert [(alert.slot, alert.problem) for alert in team.alerts] == [("RB", Problem.EMPTY)]


def test_points_say_nothing_of_a_team_defence_before_its_game() -> None:
    """It may have some for having allowed nothing so far."""
    hurt = player("Hurt", "DEF", 9.0, injury_status="Out")
    lineup = team_lineup([("DEF", hurt)], bench=[player("Spare", "DEF", 5.0)])

    [alert] = find_alerts(lineup, WEEK, {"Hurt": 10.0, "Spare": 10.0})

    assert alert.problem is Problem.OUT
    assert [option.name for option in alert.options] == ["Spare"]


def test_a_bench_player_who_has_played_for_a_team_that_let_him_go_is_no_option() -> None:
    """His new team's game is still to come, but he is locked on the bench (#561)."""
    bench = [player(name, "RB", 5.0) for name in ("Signed", "Spare")]
    lineup = team_lineup([("RB", None)], bench=bench)

    [alert] = find_alerts(lineup, WEEK, {"Signed": 18.4, "Spare": 0.0})

    assert [option.name for option in alert.options] == ["Spare"]
    assert alert.fitting == 2


@pytest.mark.parametrize("scored", [{}, {"Cut": 0.0}])
@pytest.mark.parametrize(
    ("now", "message"),
    [
        (EARLY - timedelta(minutes=1), "Cut has no NFL team, so he will not score."),
        (
            EARLY,
            "Cut has no NFL team, so he will not score unless he has already played this week.",
        ),
    ],
)
def test_a_starter_with_no_nfl_team_and_no_points_is_flagged_all_week(
    now: datetime, message: str, scored: dict[str, float]
) -> None:
    """Sleeper gives 0 to a player let go before the week and to one who played and scored
    nothing, so once a game has kicked off the words leave room for the second."""
    lineup = team_lineup(
        [("WR", player("Cut", "WR", 9.0, team=None))], bench=[player("Spare", "WR", 5.0)]
    )

    [alert] = find_alerts(lineup, GameWeek(SCHEDULE, 2026, 15, now), scored)

    assert (alert.problem, alert.message, alert.certain) == (Problem.NO_TEAM, message, True)
    assert [option.name for option in alert.options] == ["Spare"]


def test_a_game_of_another_week_does_not_soften_the_words_on_a_starter_with_no_team() -> None:
    lineup = team_lineup([("WR", player("Cut", "WR", 9.0, team=None))])
    last_week = EARLY - timedelta(weeks=1)
    others = [
        Game(2026, 14, "KC", "DAL", kickoff=last_week),
        Game(2025, 15, "GB", "DET", kickoff=last_week),
    ]
    week = GameWeek(Schedule([*SCHEDULE.games, *others]), 2026, 15, EARLY - timedelta(minutes=1))

    assert problems(lineup, week) == [
        ("WR", Problem.NO_TEAM, "Cut has no NFL team, so he will not score.")
    ]


def test_the_options_are_bench_players_who_fit_and_can_still_play() -> None:
    lineup = team_lineup(
        [("FLEX", None), ("QB", player("Hurt", "QB", 9.0, injury_status="IR"))],
        bench=[
            player("Fits", "RB", 5.0),
            player("Maybe", "TE", 5.0, injury_status="Questionable"),
            player("Passer", "QB", 5.0),
            player("Resting", "WR", 5.0, team="SEA"),
            player("Ruled", "WR", 5.0, injury_status="Doubtful"),
            player("Started", "WR", 5.0, team="GB"),
            player("Gone", "WR", 5.0, team=None),
        ],
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY + timedelta(minutes=1))

    flex, quarterback = find_alerts(lineup, after_early)
    assert [option.name for option in flex.options] == ["Fits", "Maybe"]
    assert [option.name for option in quarterback.options] == ["Passer"]


def test_a_bench_that_fits_the_slot_but_cannot_play_is_told_from_one_with_nobody() -> None:
    lineup = team_lineup(
        [("RB", None), ("TE", None), ("K", None)],
        bench=[
            player("Ruled", "RB", 5.0, injury_status="Out"),
            player("Resting", "RB", 5.0, team="SEA"),
            player("Gone", "RB", 5.0, team=None),
            player("Signed", "RB", 5.0),
            player("Started", "TE", 5.0, team="GB"),
        ],
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY)

    # Signed has played for a team that let him go, and his new team's game is still to come.
    back, end, kicker = find_alerts(lineup, after_early, {"Signed": 18.4})
    assert (back.options, back.fitting) == ((), 4)
    assert (end.options, end.fitting) == ((), 1)
    assert (kicker.options, kicker.fitting) == ((), 0)
    report = render_text(
        AlertReport(after_early, [TeamAlerts(entry(lineup), (back, kicker))], None)
    )
    assert (
        "  RB          Nobody starts here.\n"
        "              Nobody on your bench who fits this slot can play: each has no game still "
        "to come this week, has already played, or is ruled out. `sportstools waivers` ranks the "
        "free agents.\n"
        "  K           Nobody starts here.\n"
        "              Nobody on your bench fits this slot. `sportstools waivers` ranks the "
        "free agents.\n"
    ) in report


def league(**settings: object) -> League:
    data = league_json()
    return League.model_validate(data | {"settings": data["settings"] | settings})


def named(name: str) -> League:
    return league().model_copy(update={"name": name})


def entry(lineup: TeamLineup | None, **settings: object) -> LeagueLineup:
    return LeagueLineup(league(**settings), lineup)


SIDE = Matchup(roster_id=1, matchup_id=3)
EMPTY_SLOT_LINEUP = team_lineup([("QB", None)], bench=[player("Passer", "QB", 5.0)])


def test_a_league_without_a_team_is_skipped() -> None:
    assert team_alerts(entry(None), None, WEEK).skipped == NO_TEAM


def test_a_best_ball_league_is_skipped() -> None:
    assert team_alerts(entry(EMPTY_SLOT_LINEUP, best_ball=1), SIDE, WEEK).skipped == BEST_BALL


def test_a_team_without_players_is_skipped() -> None:
    nobody = team_lineup([("QB", None), ("RB", None)])

    assert team_alerts(entry(nobody), SIDE, WEEK).skipped == NO_PLAYERS


def test_a_team_of_only_reserve_and_taxi_players_has_nobody_to_start() -> None:
    listed = team_lineup([("RB", player("Hurt", "RB", 9.0))], bench=[player("Rookie", "WR", 4.0)])
    hurt, rookie = listed.starters[0].player, listed.bench[0]
    assert hurt is not None
    nobody = replace(
        listed, starters=(LineupSlot("RB", None),), bench=(), reserve=(hurt,), taxi=(rookie,)
    )

    found = has_lineup_players(nobody)
    # It says so before it looks for a game, as start/sit does.
    team = team_alerts(entry(nobody, playoff_week_start=15), None, WEEK)

    assert found is False
    assert team.skipped == NO_PLAYERS


@pytest.mark.parametrize(
    "lineup",
    [
        team_lineup([("RB", player("Rush", "RB", 9.0))]),
        # A bench player is someone to start, with every slot empty.
        EMPTY_SLOT_LINEUP,
    ],
)
def test_a_starter_or_a_bench_player_is_someone_to_start(lineup: TeamLineup) -> None:
    found = has_lineup_players(lineup)

    assert found is True


@pytest.mark.parametrize("matchup", [None, Matchup(roster_id=1)])
def test_a_team_without_a_game_in_the_playoffs_is_skipped(matchup: Matchup | None) -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=15), matchup, WEEK)

    assert team.skipped == NO_GAME


@pytest.mark.parametrize("start", [16, 0, None])
def test_a_regular_season_week_is_checked_with_or_without_a_game(start: int | None) -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=start), None, WEEK)

    assert team.skipped is None
    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]


@pytest.mark.parametrize("matchup", [None, Matchup(roster_id=1)])
def test_a_playoff_round_sleeper_has_not_paired_yet_is_checked(matchup: Matchup | None) -> None:
    """A later round waits on the one before, so Sleeper pairs nobody in it until then."""
    league = entry(EMPTY_SLOT_LINEUP, playoff_week_start=15)

    team = team_alerts(league, matchup, WEEK, paired=False)

    assert team.skipped is None
    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]


@pytest.mark.parametrize(("start", "unread"), [(15, True), (16, False), (0, False)])
def test_a_week_sleeper_gives_no_matchups_of_is_checked_and_in_the_playoffs_says_so(
    start: int, unread: bool
) -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=start), None, WEEK, paired=None)

    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]
    assert team.game_unread is unread
    assert remark(team) == (GAME_UNREAD if unread else None)


@pytest.mark.parametrize(
    ("settings", "week", "expected"),
    [
        # Four teams play two rounds, so the playoffs of weeks 13 and 14 end in week 14.
        ({"playoff_week_start": 13, "playoff_teams": 4}, 15, "its playoffs ended in week 14."),
        ({"playoff_week_start": 13, "playoff_teams": 4}, 18, "its playoffs ended in week 14."),
        # A final over two weeks ends a week later.
        (
            {"playoff_week_start": 14, "playoff_teams": 4, "playoff_round_type": TWO_WEEK_FINAL},
            17,
            "its playoffs ended in week 16.",
        ),
    ],
)
def test_after_the_league_s_last_playoff_week_its_season_is_over(
    settings: dict[str, int], week: int, expected: str
) -> None:
    over = no_game(league(**settings), week, None, paired=False)

    assert over == f"This league's season is over: {expected}"
    # Sleeper may still list the team in a game, and it is over all the same.
    assert no_game(league(**settings), week, SIDE, paired=True) == over


@pytest.mark.parametrize(
    ("settings", "week"),
    [
        # The last playoff week itself is still played.
        ({"playoff_week_start": 13, "playoff_teams": 4}, 14),
        # Without the number of playoff teams the last week is not known, and week 17 is
        # taken as the last.
        ({"playoff_week_start": 13}, 17),
        # So it is in a league without playoffs, which Sleeper gives 0 or nothing.
        ({"playoff_week_start": 0, "playoff_teams": 4}, 17),
        ({"playoff_week_start": None}, 17),
    ],
)
def test_a_season_is_not_over_until_its_last_week_is_past(
    settings: dict[str, int | None], week: int
) -> None:
    assert no_game(league(**settings), week, SIDE, paired=True) is None


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"playoff_week_start": 13}, UNKNOWN_END_OVER),
        # Sleeper gives 0, or nothing, to a league without playoffs.
        ({"playoff_week_start": 0, "playoff_teams": 4}, NO_PLAYOFFS_OVER),
        ({"playoff_week_start": None}, NO_PLAYOFFS_OVER),
    ],
)
def test_week_18_never_counts_where_the_settings_do_not_say_when_the_playoffs_end(
    settings: dict[str, int | None], expected: str
) -> None:
    found = league(**settings)

    assert no_game(found, 18, SIDE, paired=True) == expected
    assert no_game(found, 18, None, paired=False) == expected
    assert expected.endswith("so its last week is taken to be week 17.")


def test_a_league_whose_season_is_over_is_skipped() -> None:
    over = entry(EMPTY_SLOT_LINEUP, playoff_week_start=13, playoff_teams=4)

    assert team_alerts(over, SIDE, WEEK).skipped == season_over(14)


def listed(status: str, **settings: object) -> League:
    """A league Sleeper lists with `status`."""
    return league(**settings).model_copy(update={"status": status})


def complete(**settings: object) -> League:
    """A league Sleeper lists as complete."""
    return listed("complete", **settings)


def test_a_league_sleeper_lists_as_complete_before_its_last_week_is_over() -> None:
    """As one without playoffs that cuts a team each week is once it is down to its winner,
    in week 15, two weeks before week 17, its last by its settings."""
    found = complete(playoff_week_start=0)

    assert why_over(found, 15) == LISTED_COMPLETE
    assert LISTED_COMPLETE == "This league's season is over: Sleeper lists it as complete."
    assert no_game(found, 15, SIDE, paired=True) == LISTED_COMPLETE
    assert no_game(found, 15, None, paired=False) == LISTED_COMPLETE
    lineup = LeagueLineup(found, EMPTY_SLOT_LINEUP)
    assert team_alerts(lineup, SIDE, WEEK) == TeamAlerts(lineup, skipped=LISTED_COMPLETE)
    # The same league while Sleeper lists it in season is still played.
    assert why_over(league(playoff_week_start=0), 15) is None
    assert team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=0), SIDE, WEEK).alerts


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"playoff_week_start": 13, "playoff_teams": 4}, season_over(14)),
        ({"playoff_week_start": 0}, NO_PLAYOFFS_OVER),
    ],
)
def test_after_its_last_week_a_league_listed_as_complete_says_when_it_ended(
    settings: dict[str, int], expected: str
) -> None:
    """As every league did before Sleeper's status was read in these commands."""
    assert why_over(complete(**settings), 18) == expected
    assert no_game(complete(**settings), 18, SIDE, paired=True) == expected


@pytest.mark.parametrize(
    ("start", "week", "expected"),
    [(15, 15, True), (15, 18, True), (15, 14, False), (0, 15, False), (None, 15, False)],
)
def test_the_playoffs_run_from_their_first_week(
    start: int | None, week: int, expected: bool
) -> None:
    assert in_playoffs(league(playoff_week_start=start), week) is expected


def test_the_remark_is_why_a_team_was_skipped_or_that_nothing_needs_fixing() -> None:
    healthy = team_lineup([("QB", player("Quinn", "QB", 20.0))])

    assert remark(team_alerts(entry(None), None, WEEK)) == NO_TEAM
    assert remark(team_alerts(entry(healthy), SIDE, WEEK)) == NOTHING_TO_FIX
    assert remark(team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, WEEK)) is None
    unread = team_alerts(entry(healthy, playoff_week_start=15), None, WEEK, paired=None)
    assert remark(unread) == f"{NOTHING_TO_FIX} {GAME_UNREAD}"


def test_a_playoff_week_with_a_game_is_checked() -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=15), SIDE, WEEK)

    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]


def test_once_every_game_has_kicked_off_nothing_can_be_fixed() -> None:
    every_game_started = Schedule(
        [Game(2026, 15, "KC", "DAL", kickoff=EARLY), Game(2026, 14, "GB", "DET", kickoff=None)]
    )
    context = GameWeek(every_game_started, 2026, 15, KICKOFF)

    assert team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, context).skipped == LOCKED


def test_a_game_without_a_kickoff_time_is_still_to_come() -> None:
    no_time = GameWeek(Schedule([Game(2026, 15, "KC", "DAL")]), 2026, 15, KICKOFF)

    assert team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, no_time).skipped is None


AS_OF = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)


def test_the_report_lists_each_alert_with_who_could_take_the_slot() -> None:
    lineup = team_lineup(
        [
            ("QB", player("Quinn", "QB", 20.0)),
            ("RB", player("Hurt", "RB", 9.0, injury_status="Out")),
            ("WR", player("Maybe", "WR", 9.0, injury_status="Questionable")),
            ("TE", None),
        ],
        bench=[player("Spare", "RB", 5.0), player("Other", "WR", 5.0, team="DAL")],
    )
    healthy = team_lineup([("QB", player("Quinn", "QB", 20.0))], team_name="Second Squad")
    report = AlertReport(
        WEEK,
        [
            team_alerts(entry(lineup), SIDE, WEEK),
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": "Second League"}), healthy)
            ),
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": "Third League"}), None),
                skipped=NO_TEAM,
            ),
        ],
        AS_OF,
    )

    assert render_text(report) == (
        "Lineup alerts for week 15 of 2026: 3 to look at\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  RB          Hurt is listed Out. His game kicks off Sun Dec 20, 6:00 PM UTC.\n"
        "              You could start: Spare (RB, KC).\n"
        "  WR          Maybe is listed Questionable: check that he is active before kickoff. "
        "His game kicks off Sun Dec 20, 6:00 PM UTC.\n"
        "              If he sits, you could start: Other (WR, DAL).\n"
        "  TE          Nobody starts here.\n"
        "              Nobody on your bench fits this slot. `sportstools waivers` ranks the "
        "free agents.\n"
        "\n"
        "Second League (2026): Second Squad\n"
        "  Nothing to fix: every starter whose game is still to come has a game and no injury "
        "listed.\n"
        "\n"
        "Third League (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        "Injury statuses come from Sleeper's player list as of Fri Dec 18, 9:30 AM UTC. It is "
        "fetched at most once a day, as Sleeper asks, so check the latest news before kickoff.\n"
        "A starter whose game has kicked off is locked, so he is not checked.\n"
        "`sportstools start-sit` says which bench player to start, from the projections.\n"
        "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
        "Player ids: DynastyProcess."
    )


def test_a_report_without_alerts_says_so() -> None:
    report = AlertReport(WEEK, [TeamAlerts(entry(None), skipped=NO_TEAM)], None)

    assert render_text(report) == (
        "Lineup alerts for week 15 of 2026: none\n"
        "\n"
        "Synthetic League (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        "Injury statuses come from Sleeper's player list. It is fetched at most once a day, as "
        "Sleeper asks, so check the latest news before kickoff.\n"
        "A starter whose game has kicked off is locked, so he is not checked.\n"
        "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
        "Player ids: DynastyProcess."
    )


def test_a_kickoff_is_shown_in_the_time_zone_of_now() -> None:
    eastern = datetime(2026, 12, 18, 7, tzinfo=UTC).astimezone(ZoneInfo("America/New_York"))
    lineup = team_lineup([("RB", player("Hurt", "RB", 9.0, injury_status="Out"))])

    [alert] = find_alerts(lineup, GameWeek(SCHEDULE, 2026, 15, eastern))
    assert alert.message == "Hurt is listed Out. His game kicks off Sun Dec 20, 1:00 PM EST."


def guillotine(**fields: Any) -> League:
    """A made-up league of sixteen teams from week 1 that cuts the lowest score each week."""
    return League.model_validate(guillotine_json(**fields))


def test_a_league_that_cuts_a_team_each_week_is_over_after_its_last_two_teams_play() -> None:
    """Sixteen teams from week 1 are down to two in week 15."""
    found = guillotine()

    assert why_over(found, 15) is None
    assert why_over(found, 16) == guillotine_over(15)
    assert guillotine_over(15) == (
        "This league's season is over: it cuts a team each week, and its last two teams "
        "played in week 15."
    )
    assert no_game(found, 16, None, paired=False) == guillotine_over(15)
    assert league_over(found) == guillotine_over(15)


def test_the_teams_left_say_when_a_league_that_cuts_a_team_each_week_ends() -> None:
    """A first cut in week 4 leaves fifteen teams for week 5: by its settings alone the league
    would be over after week 15."""
    found = guillotine(last_chopped_leg=4)

    assert why_over(found, 16) == guillotine_over(15)
    assert why_over(found, 16, rosters(15)) is None
    assert no_game(found, 16, SIDE, paired=True, rosters=rosters(15)) is None
    # They would play past week 17, and week 18 counts in no league without playoffs.
    assert why_over(found, 18, rosters(15)) == GUILLOTINE_CAPPED
    assert league_over(found, rosters(15)) == GUILLOTINE_CAPPED


def test_once_the_last_two_teams_week_has_its_cut_the_season_is_over() -> None:
    """Sleeper has made week 15's cut, and its week has not moved on."""
    found = guillotine(last_chopped_leg=15)

    assert why_over(found, 15, rosters(1)) == guillotine_over(15)
    # Before the cut both teams are left, and week 15 is still played.
    assert why_over(guillotine(last_chopped_leg=14), 15, rosters(2)) is None


def test_a_league_of_eighteen_teams_from_week_2_says_why_week_17_is_its_last() -> None:
    found = guillotine(teams=18, start_week=2)

    assert why_over(found, 17) is None
    assert why_over(found, 18) == GUILLOTINE_CAPPED
    assert GUILLOTINE_CAPPED == (
        "This league's season is over: at one cut a week its last two teams would play after "
        "week 17, and no week after week 17 counts in a league without playoffs."
    )


def test_a_team_sleeper_has_cut_is_told_so() -> None:
    nobody = team_lineup([("QB", None), ("RB", None)])

    assert team_alerts(LeagueLineup(guillotine(), nobody), None, WEEK).skipped == CUT
    assert CUT == (
        "Your team has been cut: this league cuts the lowest score each week, and Sleeper "
        "shows your team without players."
    )


def test_a_team_with_nobody_to_start_that_is_not_cut_has_no_players() -> None:
    listed = team_lineup([("RB", player("Hurt", "RB", 9.0))])
    hurt = listed.starters[0].player
    assert hurt is not None
    injured = replace(listed, starters=(LineupSlot("RB", None),), reserve=(hurt,))
    nobody = team_lineup([("QB", None), ("RB", None)])

    # A team of only a player on injured reserve is still in the league.
    assert team_alerts(LeagueLineup(guillotine(), injured), None, WEEK).skipped == NO_PLAYERS
    # Before the draft no team has players, and none is cut.
    before = LeagueLineup(guillotine(status="pre_draft"), nobody)
    assert team_alerts(before, None, WEEK).skipped == NO_PLAYERS


@pytest.mark.parametrize(
    ("found", "week", "expected"),
    [
        (guillotine(status="complete", last_chopped_leg=15), 15, LISTED_COMPLETE),
        (complete(playoff_week_start=15), 15, LISTED_COMPLETE),
        (league(playoff_week_start=13, playoff_teams=4), 15, season_over(14)),
        # Still to be played, and before the draft.
        (league(playoff_week_start=15), 15, None),
        (guillotine(status="pre_draft"), 1, None),
        # Never drafted, in a week after its last.
        (guillotine(status="pre_draft"), 16, None),
        (guillotine(status="drafting"), 16, None),
        (listed("pre_draft", playoff_week_start=13, playoff_teams=4), 15, None),
        (listed("drafting", playoff_week_start=13, playoff_teams=4), 15, None),
        # In play, so Sleeper has cut the team, and says so until it lists the league as
        # complete, though the last two teams have played.
        (guillotine(), 15, CUT),
        (guillotine(last_chopped_leg=15), 16, CUT),
    ],
    ids=[
        "guillotine",
        "listed complete",
        "last week over",
        "in play",
        "before the draft",
        "guillotine never drafted",
        "guillotine drafting",
        "never drafted",
        "drafting",
        "cut",
        "cut, after the last week",
    ],
)
def test_a_team_without_players_is_told_the_season_is_over_before_that_it_has_none(
    found: League, week: int, expected: str | None
) -> None:
    """Sleeper can show a team without players once its league is over (#396)."""
    nobody = team_lineup([("QB", None), ("RB", None)])

    assert why_empty(found, nobody, week) == expected
    skipped = team_alerts(LeagueLineup(found, nobody), None, replace(WEEK, week=week)).skipped
    assert skipped == (expected or NO_PLAYERS)


def test_the_alerts_count_a_league_s_weeks_from_the_rosters_given() -> None:
    found = LeagueLineup(guillotine(last_chopped_leg=4), EMPTY_SLOT_LINEUP)
    games = Schedule([Game(2026, 16, "KC", "DAL", kickoff=KICKOFF + timedelta(weeks=1))])
    week = GameWeek(games, 2026, 16, BEFORE)

    assert team_alerts(found, None, week).skipped == guillotine_over(15)
    team = team_alerts(found, None, week, rosters=rosters(15))
    assert team.skipped is None
    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]
