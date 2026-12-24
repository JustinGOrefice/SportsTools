from typing import Any

from sportstools.lineup import alerts
from sportstools.lineup.advice import Change, advise
from sportstools.lineup.matchup import (
    Basis,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    Swap,
    assess,
    side,
)
from sportstools.lineup.matchup_report import (
    BEST_ALREADY,
    FAVOURITE,
    MEDIAN,
    NO_OPPONENT,
    NOTES,
    ROUND,
    STARTERS_LOCKED,
    UNDERDOG,
    WEEK_LOCKED,
    MatchupReport,
    TeamMatchup,
    cautions,
    describe_swap,
    headline,
    label,
    render_text,
    risk,
    round_total,
)
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import League
from tests.fakes import league_json
from tests.lineup.builders import BEFORE, LINES, player, team_lineup

ATTRIBUTION = (
    "Player statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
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


def test_a_swap_to_a_bench_player_from_betting_lines_says_so_and_names_his_range() -> None:
    steady = player("Steady", "RB", 12.0, team="KC", opponent="DAL", spread=3.0)
    rookie = player(
        "Risky Rookie", "RB", 11.0, team="DET", opponent="GB", spread=12.0, lines=LINES, games=0
    )
    passer = player("Passer", "QB", 15.0, team="MIA", opponent="BUF", spread=4.0)
    lineup = team_lineup([("QB", passer), ("RB", steady)], [rookie])
    advice = advise(lineup, {found.player_id: found for found in (steady, rookie, passer)}, BEFORE)
    mine = side("Synthetic Squad", [("QB", passer), ("RB", steady)], BEFORE, {})
    rival = side(
        "Rival Squad",
        [
            ("QB", player("Other", "QB", 25.0, team="SEA", opponent="NYJ", spread=3.0)),
            ("RB", player("Their Back", "RB", 14.0, team="NYJ", opponent="SEA", spread=3.0)),
        ],
        BEFORE,
        {},
    )

    outlook = assess(mine, advice, rival, BEFORE, {})

    # He is in neither lineup the cautions name, so the swap itself says what he rests on.
    assert [swap.start.name for swap in outlook.swaps] == ["Risky Rookie"]
    assert cautions(outlook, median=False) == []
    assert risk(outlook)[1].endswith(
        "his projection typically misses by 12.0 points, against 3.0. Risky Rookie is "
        "projected from betting lines, not checked on past seasons, and his ± range is the "
        "usual one for his position and projection size, measured on other projections."
    )


def test_a_swap_between_two_players_from_betting_lines_names_both() -> None:
    swap = Swap(
        player("Wild Rookie", "WR", 9.0, spread=11.0, lines=LINES),
        player("Calm Rookie", "WR", 10.0, spread=4.0, lines=LINES),
        "WR",
        1.0,
        0.2,
    )

    assert describe_swap(swap, 0.1).endswith(
        "against 4.0. Wild Rookie and Calm Rookie are projected from betting lines, not checked "
        "on past seasons, and their ± ranges are the usual ones for their positions and "
        "projection sizes, measured on other projections."
    )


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
            "engine would set it, with the injury statuses of today. Either may change."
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


def test_a_starter_projected_from_betting_lines_is_labelled_and_named_in_the_cautions() -> None:
    rookie = entry("WR", "Rookie", 9.0, lines=LINES, games=0)
    started = entry("RB", "Started", 7.0, lines=LINES, games=0, basis=Basis.LIVE, so_far=2.0)
    scored = entry("TE", "Scored", 6.0, lines=LINES, games=0, basis=Basis.SCORED)
    theirs = Side("Rival Squad", (RIVAL.entries[0], entry("WR", "Their Rookie", 8.0, lines=LINES)))
    mine = Side(MINE.team_name, (MINE.entries[0], rookie, started, scored))
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Bench Rookie", 9.5, lines=LINES)))
    change = Change("WR", better.entries[1].player, rookie.player, 0.5)

    found = cautions(MatchupOutlook(mine, theirs, 0.5, (change,), better, 0.55), median=False)

    assert label(rookie) == "betting lines"
    # A live or scored starter's label says what his points are instead.
    assert label(started) == "2.0 so far, game on"
    assert label(scored) == "scored"
    assert label(MINE.entries[1]) == ""
    # Everyone whose projection the chances count, on either side and either lineup, once.
    assert found[0] == (
        "Projected from betting lines, not checked on past seasons, nor are their ± ranges, "
        "which the win chance counts: Rookie (WR, KC), Started (WR, KC), Bench Rookie (WR, KC), "
        "Their Rookie (WR, KC)."
    )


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
