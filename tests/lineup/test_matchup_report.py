from typing import Any

from sportstools.lineup import alerts
from sportstools.lineup.advice import Change
from sportstools.lineup.best_ball import BestBallSurvival
from sportstools.lineup.matchup import (
    Basis,
    BestBall,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    Swap,
)
from sportstools.lineup.matchup_report import (
    BEST_ALREADY,
    BEST_BALL_HOW,
    BEST_BALL_MEDIAN_HOW,
    BEST_BALL_MINE_TITLE,
    BEST_BALL_SET,
    BEST_BALL_SURVIVAL_HOW,
    BEST_BALL_SURVIVAL_LEAD,
    FAVOURITE,
    MEDIAN,
    MEDIAN_HOW,
    MINE_TITLE,
    NO_OPPONENT,
    NOTES,
    ROUND,
    STARTERS_LOCKED,
    STEADIER,
    SURVIVAL_HOW,
    SURVIVAL_LEAD,
    SURVIVE_BEST_ALREADY,
    SWING_HIGH,
    UNDERDOG,
    WEEK_LOCKED,
    MatchupReport,
    TeamMatchup,
    cautions,
    describe_swap,
    headline,
    render_text,
    risk,
    round_total,
    survival_cautions,
    survival_headline,
    survival_lead,
    survival_risk,
    survival_rows,
    survival_table,
    survival_title,
    titles,
)
from sportstools.lineup.race import Score
from sportstools.lineup.survival import SurvivalOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import League
from tests.fakes import league_json
from tests.lineup.builders import BEFORE, player, team_lineup

ATTRIBUTION = (
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess."
)


def entry(slot: str, name: str, points: float, spread: float = 5.0, **fields: Any) -> Entry:
    basis = fields.pop("basis", Basis.PROJECTED)
    so_far = fields.pop("so_far", 0.0)
    position = fields.pop("position", "WR")
    outlook = player(name, position, points, spread=spread, **fields)
    counted = basis in (Basis.PROJECTED, Basis.LIVE)
    return Entry(slot, outlook, basis, points, spread if counted else 0.0, so_far)


MINE = Side(
    "Synthetic Squad", (entry("QB", "Passer", 20.0, 3.0), entry("WR", "Catcher", 12.0, 4.0))
)
RIVAL = Side("Rival Squad", (entry("QB", "Other", 18.0, 3.0), entry("WR", "Wideout", 11.0, 4.0)))


def test_the_headline_with_the_lineup_as_set_only() -> None:
    outlook = MatchupOutlook(MINE, RIVAL, 0.6382)

    assert headline(outlook) == [
        "Chance to win: 64% with your lineup as set.",
        "Projected score: 32.0 ± 5.0 against 29.0 ± 5.0.",
    ]


def test_the_headline_with_the_start_sit_changes() -> None:
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
    change = Change("WR", better.entries[1].player, MINE.entries[1].player, 3.0)
    outlook = MatchupOutlook(MINE, RIVAL, 0.6382, (change,), better, 0.8)

    assert headline(outlook) == [
        "Chance to win: 64% with your lineup as set, 80% with the start/sit changes.",
        "Projected score: 32.0 ± 5.0 as set and 35.0 ± 5.0 with the changes, against 29.0 ± 5.0.",
    ]


def test_without_a_swap_the_most_points_is_the_best_chance() -> None:
    assert risk(MatchupOutlook(MINE, RIVAL, 0.6382)) == [BEST_ALREADY]
    assert BEST_ALREADY.startswith(
        "No bench player raises the chance to win by 0.5 percentage points or more"
    )


def test_an_underdog_is_told_why_a_riskier_player_helps() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    risky = player("Risky", "RB", 11.0, team="DAL", spread=12.0)
    swap = Swap(risky, steady, "RB", 1.0, 0.063)
    outlook = MatchupOutlook(RIVAL, MINE, 0.031, swaps=(swap,))

    assert risk(outlook) == [
        UNDERDOG,
        (
            "Starting Risky (RB, DAL) in place of Steady at RB gives up 1.0 expected points and "
            "raises the chance to win from 3% to 6%: his projection typically misses by 12.0 "
            "points, against 3.0."
        ),
    ]


def test_a_favourite_is_told_a_steadier_score_helps() -> None:
    swap = Swap(
        player("Steady", "RB", 29.98, spread=2.0), player("Risky", "RB", 30.0), "RB", 0.02, 0.9
    )
    outlook = MatchupOutlook(MINE, RIVAL, 0.8, swaps=(swap,))

    lead, text = risk(outlook)
    assert lead == FAVOURITE
    assert "gives up no expected points and raises the chance to win from 80% to 90%" in text
    assert describe_swap(swap, 0.8) == text


def other(week: int, counted: Counted, mine: Side = MINE, theirs: Side = RIVAL) -> OtherWeek:
    return OtherWeek((15, 16), week, counted, mine, theirs)


def scored(team_name: str, points: float) -> Side:
    return Side(team_name, (Entry("", None, Basis.SCORED, points, so_far=points),))


# Each starter's game has kicked off: one is over and the other is on.
KICKED_OFF = Side(
    "Synthetic Squad",
    (
        entry("QB", "Passer", 24.5, basis=Basis.SCORED, so_far=24.5),
        entry("WR", "Catcher", 14.0, 2.0, basis=Basis.LIVE, so_far=9.0),
    ),
)


def test_once_every_game_of_the_week_has_kicked_off_the_lineup_is_locked() -> None:
    # The empty slot has nobody who could still play to fill it.
    empty = Side(MINE.team_name, (*KICKED_OFF.entries, Entry("FLEX", None, Basis.EMPTY, 0.0)))

    assert risk(MatchupOutlook(empty, RIVAL, 0.7, locked=True)) == [WEEK_LOCKED]
    assert WEEK_LOCKED == "Every game this week has kicked off, so the lineup is locked."


def test_a_locked_week_reads_as_it_does_on_the_alerts_page() -> None:
    assert WEEK_LOCKED == alerts.LOCKED


def test_once_every_starter_s_game_has_kicked_off_the_lineup_is_locked() -> None:
    # A game still to come leaves only bench players, who have no starter to replace.
    assert risk(MatchupOutlook(KICKED_OFF, RIVAL, 0.7)) == [STARTERS_LOCKED]
    assert STARTERS_LOCKED == "Every starter's game has kicked off, so the lineup is locked."


def test_a_locked_first_week_of_a_round_leaves_the_next_week_to_set() -> None:
    first = MatchupOutlook(KICKED_OFF, RIVAL, 0.7, other=other(16, Counted.ADVISED), locked=True)
    last = MatchupOutlook(KICKED_OFF, RIVAL, 0.7, other=other(15, Counted.PLAYED), locked=True)
    starters_only = MatchupOutlook(KICKED_OFF, RIVAL, 0.7, other=other(16, Counted.SET))

    assert risk(first) == [f"{WEEK_LOCKED} Week 16's lineup is still to set."]
    assert risk(last) == [WEEK_LOCKED]
    assert risk(starters_only) == [f"{STARTERS_LOCKED} Week 16's lineup is still to set."]


def test_a_locked_round_keeps_its_score_and_says_the_lineup_is_locked() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", KICKED_OFF.entries[0].player)])
    theirs = Side("Rival Squad", (entry("QB", "Other", 21.0, basis=Basis.SCORED, so_far=21.0),))
    next_week = other(16, Counted.ADVISED, MINE, RIVAL)
    outlook = MatchupOutlook(KICKED_OFF, theirs, 0.81, other=next_week, locked=True)
    report = MatchupReport(2026, 15, BEFORE, [TeamMatchup(LeagueLineup(league, lineup), outlook)])

    text = render_text(report)

    assert (
        "Synthetic League (2026), week 15: Synthetic Squad against Rival Squad\n"
        "  Chance to win the round of weeks 15 and 16: 81% with your lineup as set.\n"
        "  Projected score in week 15: 38.5 ± 2.0 against 21.0 ± 0.0.\n"
        "  Projected score in week 16, with the lineup the start/sit engine would set for each "
        "team: 32.0 ± 5.0 against 29.0 ± 5.0.\n"
        "  Round score so far, from week 15: 33.50 against 21.00. Week 16 is still to play.\n"
        "  Projected round total: 70.5 ± 5.4 against 50.0 ± 5.0.\n"
        "  A riskier or steadier choice\n"
        "    Every game this week has kicked off, so the lineup is locked. Week 16's lineup is "
        "still to set.\n"
    ) in text
    assert BEST_ALREADY not in text


def test_the_headline_of_a_round_s_first_week_follows_with_the_next() -> None:
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
    change = Change("WR", better.entries[1].player, MINE.entries[1].player, 3.0)
    next_week = other(16, Counted.ADVISED)
    outlook = MatchupOutlook(MINE, RIVAL, 0.71, (change,), better, 0.85, other=next_week)

    assert headline(outlook) == [
        (
            "Chance to win the round of weeks 15 and 16: 71% with your lineup as set, 85% with the "
            "start/sit changes."
        ),
        (
            "Projected score in week 15: 32.0 ± 5.0 as set and 35.0 ± 5.0 with the changes, "
            "against 29.0 ± 5.0."
        ),
        (
            "Projected score in week 16, with the lineup the start/sit engine would set for each "
            "team: 32.0 ± 5.0 against 29.0 ± 5.0."
        ),
        # The weeks are independent, so the spreads add as squares: √(5² + 5²) is about 7.1.
        (
            "Projected round total: 64.0 ± 7.1 as set and 67.0 ± 7.1 with the changes, against "
            "58.0 ± 7.1."
        ),
    ]


def test_the_headline_of_a_round_s_second_week_starts_from_the_first() -> None:
    first = OtherWeek(
        (15, 16), 15, Counted.PLAYED, scored("Synthetic Squad", 90.25), scored("Rival", 101.5)
    )

    assert headline(MatchupOutlook(MINE, RIVAL, 0.02, other=first)) == [
        "Chance to win the round of weeks 15 and 16: 2% with your lineup as set.",
        "Final score in week 15: 90.25 against 101.50, so you start week 16 11.25 points behind.",
        "Projected score in week 16: 32.0 ± 5.0 against 29.0 ± 5.0.",
        "Round score so far, from week 15: 90.25 against 101.50. Week 16 is still to play.",
        "Projected round total: 122.2 ± 5.0 against 130.5 ± 5.0.",
    ]
    on = other(15, Counted.SET)
    assert headline(MatchupOutlook(MINE, RIVAL, 0.6, other=on))[1] == (
        "Projected score in week 15, as set, with the points so far: 32.0 ± 5.0 against 29.0 ± 5.0."
    )


def test_the_round_s_score_so_far_adds_the_points_of_games_on_in_both_weeks() -> None:
    first = OtherWeek(
        (15, 16), 15, Counted.PLAYED, scored("Synthetic Squad", 90.25), scored("Rival", 101.5)
    )
    # Week 16 is on: the passer has 8.5 so far, and the rival's starters have not kicked off.
    live = entry("QB", "Passer", 26.0, 2.0, basis=Basis.LIVE, so_far=8.5)
    mine = Side(MINE.team_name, (live, MINE.entries[1]))

    lines = headline(MatchupOutlook(mine, RIVAL, 0.1, other=first))

    assert lines[-2] == "Round score so far, from weeks 15 and 16: 98.75 against 101.50."
    # A round of one week has no total of its own: the projected score is the round's.
    assert round_total(MatchupOutlook(MINE, RIVAL, 0.5)) == []


def test_cautions_say_what_the_chance_over_a_round_rests_on() -> None:
    defence = entry("DEF", "Defence", 0.0, position="DEF", basis=Basis.UNPROJECTED)
    playing = entry("QB", "Playing", 14.5, basis=Basis.LIVE, so_far=4.5)
    mine = Side("Synthetic Squad", (defence,))
    earlier = other(15, Counted.SET, Side("Synthetic Squad", (defence, playing)))
    later = other(16, Counted.ADVISED)

    assert cautions(MatchupOutlook(mine, RIVAL, 0.5, other=earlier), median=False) == [
        # The defence counts as 0 in both weeks, and is named once.
        "No projection, so each counts as 0: Defence (DEF, KC).",
        (
            "Games on now, counted at the points so far and the share of each projection for the "
            "time left, which is rough: Playing (WR, KC). Run this again once they end."
        ),
        ROUND,
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5, other=later), median=False) == [
        ROUND,
        (
            "Nobody has set a lineup for week 16 yet, so each team counts as the start/sit "
            "engine would set it, with the injury statuses of today, of which Out and Doubtful "
            "cover only the next week to be played. The lineups and the statuses may change."
        ),
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5), median=False, unpaired=16) == [
        (
            "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
            "week 16, so the chance is for this week alone."
        )
    ]


def test_cautions_name_what_the_figures_rest_on() -> None:
    theirs = Side(
        "Rival Squad",
        (
            Entry("FLEX", None, Basis.EMPTY, 0.0),
            entry("RB", "Hurt", 0.0, injury_status="Out", basis=Basis.OUT),
            entry("DEF", "Defence", 0.0, position="DEF", basis=Basis.UNPROJECTED),
            entry("QB", "Playing", 14.5, basis=Basis.LIVE, so_far=4.5),
        ),
    )
    mine = Side(
        "Synthetic Squad", (entry("K", "Kicker", 0.0, position="K", basis=Basis.UNPROJECTED),)
    )

    assert cautions(MatchupOutlook(mine, theirs, 0.5), median=True) == [
        (
            "Rival Squad starts 2 slots that will not score as it stands, so they may still change "
            "their lineup."
        ),
        "No projection, so each counts as 0: Kicker (K, KC), Defence (DEF, KC).",
        (
            "Games on now, counted at the points so far and the share of each projection for the "
            "time left, which is rough: Playing (WR, KC). Run this again once they end."
        ),
        MEDIAN,
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5), median=False) == []


def test_no_opponent_may_change_a_lineup_once_the_week_is_locked() -> None:
    empty = Side("Rival Squad", (Entry("FLEX", None, Basis.EMPTY, 0.0),))

    assert cautions(MatchupOutlook(MINE, empty, 0.5), median=False) == [
        (
            "Rival Squad starts 1 slot that will not score as it stands, so they may still change "
            "their lineup."
        )
    ]
    assert cautions(MatchupOutlook(MINE, empty, 0.5, locked=True), median=False) == []


def test_the_report_lists_both_lineups_and_the_notes() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", MINE.entries[0].player), ("WR", MINE.entries[1].player)])
    theirs = Side(
        "Rival Squad",
        (
            entry("QB", "Other", 18.0, 3.0, opponent="DAL", home=True),
            entry("WR", "Done", 9.5, basis=Basis.SCORED, opponent="DAL", home=False),
            Entry("FLEX", None, Basis.EMPTY, 0.0),
        ),
    )
    teams = [
        TeamMatchup(LeagueLineup(league, lineup), MatchupOutlook(MINE, theirs, 0.9123)),
        TeamMatchup(LeagueLineup(league, lineup), skipped=NO_OPPONENT),
        TeamMatchup(LeagueLineup(league, None), skipped="You have no team in this league."),
    ]
    report = MatchupReport(2026, 15, BEFORE, teams, "Projections assume the player plays.")

    assert render_text(report) == "\n".join(
        [
            "Chance to win in week 15 of 2026",
            "",
            "Synthetic League (2026), week 15: Synthetic Squad against Rival Squad",
            "  Chance to win: 91% with your lineup as set.",
            "  Projected score: 32.0 ± 5.0 against 27.5 ± 3.0.",
            "  A riskier or steadier choice",
            f"    {BEST_ALREADY}",
            "  Your starters as set",
            "    Slot        Player                                      Opp   Points   +/-",
            "    QB          Passer (WR, KC)                                     20.0   3.0",
            "    WR          Catcher (WR, KC)                                    12.0   4.0",
            "  Starters for Rival Squad",
            "    Slot        Player                                      Opp   Points   +/-",
            "    QB          Other (WR, KC)                              DAL     18.0   3.0",
            (
                "    WR          Done (WR, KC)                               @DAL     9.5"
                "        scored"
            ),
            "    FLEX        (nobody)                                             0.0",
            (
                "  - Rival Squad starts 1 slot that will not score as it stands, so they may still "
                "change their lineup."
            ),
            "",
            "Synthetic League (2026), week 15: Synthetic Squad",
            f"  {NO_OPPONENT}",
            "",
            "Synthetic League (2026), week 15",
            "  You have no team in this league.",
            "",
            *NOTES,
            "Projections assume the player plays.",
            ATTRIBUTION,
        ]
    )


def test_a_starter_in_a_game_on_now_shows_his_points_so_far() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", MINE.entries[0].player)])
    playing = entry("RB", "Playing", 11.75, 3.5, basis=Basis.LIVE, so_far=4.25, opponent="DAL")
    outlook = MatchupOutlook(Side("Synthetic Squad", (playing,)), RIVAL, 0.2)
    report = MatchupReport(2026, 15, BEFORE, [TeamMatchup(LeagueLineup(league, lineup), outlook)])

    text = render_text(report)

    row = "    RB          Playing (WR, KC)                            @DAL    11.8   3.5"
    assert f"{row}  4.2 so far, game on\n" in text
    assert "  - Games on now, counted at the points so far" in text
    assert text.endswith(f"{NOTES[-1]}\n{ATTRIBUTION}")


def best_ball_outlook(*, round_weeks: tuple[int, ...] = ()) -> MatchupOutlook:
    found = BestBall(0.712, 34.26, 5.81, 30.04, 5.12, round_weeks)
    return MatchupOutlook(MINE, RIVAL, found.chance, best_ball=found)


def test_a_best_ball_headline_gives_the_chance_and_the_scores_of_the_best_lineups() -> None:
    assert headline(best_ball_outlook()) == [
        "Chance to win: 71%, with each team scoring its best lineup of the week.",
        "Projected score: 34.3 ± 5.8 against 30.0 ± 5.1.",
    ]


def test_a_best_ball_headline_gives_the_game_against_the_median_last() -> None:
    found = BestBall(0.712, 34.26, 5.81, 30.04, 5.12, median=0.4416)
    outlook = MatchupOutlook(MINE, RIVAL, found.chance, best_ball=found)

    assert headline(outlook)[-1] == (
        "Chance to finish in the top half of the week's scores, for the game against the "
        "median: 44%, with each team scoring its best lineup."
    )
    assert cautions(outlook, median=True) == [BEST_BALL_HOW, BEST_BALL_MEDIAN_HOW]
    assert MEDIAN not in cautions(outlook, median=True)


def test_a_best_ball_league_has_nothing_to_choose() -> None:
    assert risk(best_ball_outlook()) == [BEST_BALL_SET]


def test_a_best_ball_league_lists_everyone_who_can_score() -> None:
    assert titles(best_ball_outlook()) == (
        "Your players who can score",
        "Players who can score for Rival Squad",
    )
    assert titles(MatchupOutlook(MINE, RIVAL, 0.5)) == (
        "Your starters as set",
        "Starters for Rival Squad",
    )


def test_best_ball_cautions_name_what_the_chance_rests_on() -> None:
    mine = Side(
        MINE.team_name,
        (
            entry("QB", "Passer", 20.0, basis=Basis.LIVE, so_far=6.0, position="QB"),
            entry("DEF", "Defence", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
        ),
    )
    found = BestBall(0.6, 30.0, 4.0, 28.0, 4.0, (15, 16))
    outlook = MatchupOutlook(mine, RIVAL, 0.6, best_ball=found)

    assert cautions(outlook, median=True) == [
        "No projection, so each counts as 0: Defence (DEF, KC).",
        (
            "Games on now, counted at the points so far and the share of each projection for "
            "the time left, which is rough: Passer (QB, KC). Run this again once they end."
        ),
        BEST_BALL_HOW,
        (
            "This playoff round lasts weeks 15 and 16, but in a best-ball league the chance "
            "is for this week alone."
        ),
        MEDIAN,
    ]
    assert cautions(best_ball_outlook(), median=False) == [BEST_BALL_HOW]


def test_the_median_game_follows_the_chance_to_win_with_the_lineup_as_set() -> None:
    outlook = MatchupOutlook(MINE, RIVAL, 0.6382, median=0.5512)

    assert headline(outlook)[-1] == (
        "Chance to finish in the top half of the week's scores, for the game against the "
        "median: 55% with your lineup as set."
    )
    assert cautions(outlook, median=True) == [MEDIAN_HOW]


THIRD = Side("Third Squad", (entry("QB", "Third", 17.0, 3.0), entry("WR", "Thirdwide", 9.0, 4.0)))


def survival(**fields: Any) -> SurvivalOutlook:
    """Your team, 1, against two others left: the rival, 2, and a third team, 3."""
    others = fields.pop("others", {2: RIVAL, 3: THIRD})
    return SurvivalOutlook(MINE, 1, others, fields.pop("chance", 0.8123), **fields)


def test_the_chance_to_survive_with_the_lineup_as_set_only() -> None:
    assert survival_headline(survival()) == [
        "Chance to survive this week's cut: 81% with your lineup as set.",
        "Projected score: 32.0 ± 5.0.",
        "3 teams are left, and the lowest score this week is cut.",
    ]


def test_the_chance_to_survive_with_the_start_sit_changes() -> None:
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
    change = Change("WR", better.entries[1].player, MINE.entries[1].player, 3.0)
    outlook = survival(changes=(change,), recommended=better, recommended_chance=0.9)

    assert survival_headline(outlook)[:2] == [
        (
            "Chance to survive this week's cut: 81% with your lineup as set, 90% with the "
            "start/sit changes."
        ),
        "Projected score: 32.0 ± 5.0 as set and 35.0 ± 5.0 with the changes.",
    ]


def test_a_swap_is_told_by_the_score_it_starts() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    risky = player("Risky", "RB", 11.0, team="DAL", spread=12.0)
    riskier = survival(chance=0.2, swaps=(Swap(risky, steady, "RB", 1.0, 0.263),))
    steadier = survival(swaps=(Swap(steady, risky, "RB", 0.0, 0.85),))

    assert survival_risk(riskier) == [
        SWING_HIGH,
        (
            "Starting Risky (RB, DAL) in place of Steady at RB gives up 1.0 expected points and "
            "raises the chance to survive the cut from 20% to 26%: his projection typically "
            "misses by 12.0 points, against 3.0."
        ),
    ]
    assert survival_risk(steadier)[0] == STEADIER
    assert "raises the chance to survive the cut from 81% to 85%" in survival_risk(steadier)[1]
    assert survival_risk(survival()) == [SURVIVE_BEST_ALREADY]


def test_a_locked_lineup_has_nothing_to_choose_for_the_cut() -> None:
    scored = Side(MINE.team_name, (entry("QB", "Passer", 20.0, basis=Basis.SCORED),))

    assert survival_risk(survival(locked=True)) == [WEEK_LOCKED]
    assert survival_risk(SurvivalOutlook(scored, 1, {2: RIVAL}, 0.5)) == [STARTERS_LOCKED]


def test_the_teams_left_are_listed_likeliest_to_be_cut_first() -> None:
    # Made-up chances in another order than the points: the rival's 29.0 is the likeliest to be
    # the lowest, ahead of the third team's 26.0.
    outlook = survival(lowest={1: 0.1877, 2: 0.5123, 3: 0.3})

    assert survival_rows(outlook) == [
        ("Rival Squad", "29.0", "5.0", "51%"),
        ("Third Squad", "26.0", "5.0", "30%"),
        ("Synthetic Squad (you)", "32.0", "5.0", "19%"),
    ]
    assert survival_table(outlook)[0] == f"{'Team':<44}  Points   +/-  Lowest"


def test_a_settled_cut_says_so() -> None:
    outlook = survival(others={2: RIVAL}, lowest={1: 0.0, 2: 1.0})

    assert [row[3] for row in survival_rows(outlook)] == ["100%", "0%"]


def test_the_cautions_name_your_players_and_count_the_other_teams() -> None:
    mine = Side(
        MINE.team_name,
        (
            entry("QB", "Passer", 20.0, basis=Basis.LIVE, so_far=8.0, team="KC"),
            entry("WR", "Newcomer", 0.0, basis=Basis.UNPROJECTED),
        ),
    )
    live = Side("Live Squad", (entry("QB", "Other", 18.0, basis=Basis.LIVE, so_far=4.0),))
    empty = Side("Empty Squad", (Entry("K", None, Basis.EMPTY, 0.0, 0.0),))
    unprojected = Side("New Squad", (entry("WR", "Rookie", 0.0, basis=Basis.UNPROJECTED),))
    outlook = SurvivalOutlook(
        mine, 1, {2: live, 3: empty, 4: unprojected, 5: THIRD}, 0.5, paired_with="Rival Squad"
    )

    assert survival_cautions(outlook) == [
        (
            "Sleeper lists Rival Squad as your opponent this week. This league cuts the lowest "
            "score of all the teams left, so that game is left out."
        ),
        (
            "1 other team starts a slot that will not score as it stands, so they may still "
            "change their lineup."
        ),
        "No projection, so each counts as 0: Newcomer (WR, KC) and starters of 1 other team.",
        (
            "Games on now, counted at the points so far and the share of each projection for "
            "the time left, which is rough: Passer (WR, KC) and starters of 1 other team. Run "
            "this again once they end."
        ),
        SURVIVAL_HOW,
    ]


def test_the_cautions_of_a_plain_cut_explain_the_chance_alone() -> None:
    empty = Side("Empty Squad", (Entry("K", None, Basis.EMPTY, 0.0, 0.0),))

    assert survival_cautions(survival()) == [SURVIVAL_HOW]
    assert survival_cautions(survival(others={2: RIVAL, 3: empty, 4: empty}))[0].startswith(
        "2 other teams start a slot that will not score"
    )
    # Once every game of the week has kicked off no team can change its lineup.
    locked = survival(others={2: RIVAL, 3: empty}, locked=True)
    assert survival_cautions(locked) == [SURVIVAL_HOW]


# Made-up best lineups of the week for your team, 1, the rival, 2, and the third team, 3, in a
# best-ball league: their scores and their chances to be the lowest.
DRAWN = BestBallSurvival(
    lowest={1: 0.1, 2: 0.6, 3: 0.3},
    scores={1: Score(40.04, 6.0), 2: Score(31.0, 5.5), 3: Score(33.2, 4.0)},
)


def test_a_best_ball_cut_counts_each_team_s_best_lineup() -> None:
    outlook = survival(best_ball=DRAWN, chance=0.9, lowest=DRAWN.lowest)

    assert survival_headline(outlook) == [
        (
            "Chance to survive this week's cut: 90%, with each team scoring its best lineup of the "
            "week."
        ),
        "Projected score: 40.0 ± 6.0.",
        "3 teams are left, and the lowest score this week is cut.",
    ]
    # The best lineups' scores, not the starters', which are 32.0, 29.0 and 26.0.
    assert survival_rows(outlook) == [
        ("Rival Squad", "31.0", "5.5", "60%"),
        ("Third Squad", "33.2", "4.0", "30%"),
        ("Synthetic Squad (you)", "40.0", "6.0", "10%"),
    ]
    assert (survival_lead(outlook), survival_title(outlook)) == (
        BEST_BALL_SURVIVAL_LEAD,
        BEST_BALL_MINE_TITLE,
    )
    assert (survival_lead(survival()), survival_title(survival())) == (SURVIVAL_LEAD, MINE_TITLE)


def test_a_best_ball_cut_s_teams_level_on_their_chance_are_ordered_by_their_best_lineups() -> None:
    # As set the third team's 26.0 is below your 32.0, but your best lineup's 30.0 is below
    # its 33.2.
    lowest = {1: 0.01, 2: 0.98, 3: 0.01}
    scores = {1: Score(30.0, 6.0), 2: Score(20.0, 5.5), 3: Score(33.2, 4.0)}
    drawn = BestBallSurvival(lowest, scores)

    assert [row[0] for row in survival_rows(survival(best_ball=drawn, lowest=lowest))] == [
        "Rival Squad",
        "Synthetic Squad (you)",
        "Third Squad",
    ]


def test_a_best_ball_cut_has_nothing_to_choose_even_once_locked() -> None:
    assert survival_risk(survival(best_ball=DRAWN)) == [BEST_BALL_SET]
    assert survival_risk(survival(best_ball=DRAWN, locked=True)) == [BEST_BALL_SET]


def test_a_best_ball_cut_s_cautions_count_every_player_and_no_slot() -> None:
    """Nobody sets a lineup, so another team's player who will not score is no slot left to
    change: he is one of the players its best lineup is drawn from."""
    empty = Side("Empty Squad", (Entry("K", None, Basis.EMPTY, 0.0, 0.0),))
    unprojected = Side("New Squad", (entry("WR", "Rookie", 0.0, basis=Basis.UNPROJECTED),))
    live = Side("Live Squad", (entry("QB", "Other", 18.0, basis=Basis.LIVE, so_far=4.0),))
    others = {2: empty, 3: unprojected, 4: live}
    teams = range(1, 5)
    drawn = BestBallSurvival(dict.fromkeys(teams, 0.25), dict.fromkeys(teams, Score(1.0, 1.0)))

    assert survival_cautions(survival(others=others, best_ball=drawn)) == [
        "No projection, so each counts as 0: players of 1 other team.",
        (
            "Games on now, counted at the points so far and the share of each projection for "
            "the time left, which is rough: players of 1 other team. Run this again once they "
            "end."
        ),
        BEST_BALL_HOW,
        BEST_BALL_SURVIVAL_HOW,
    ]
