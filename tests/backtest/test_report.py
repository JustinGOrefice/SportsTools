from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sportstools.backtest.models import GradedMatchup, WeekReplay
from sportstools.backtest.report import (
    BacktestReport,
    Setup,
    build_report,
    chart,
    difference,
    gap_line,
    headline,
    join,
    link_line,
    matchup_headline,
    matchup_lines,
    matchup_spread_line,
    matchups_title,
    render_html,
    render_text,
    score_lines,
    signed,
    spread_line,
)
from sportstools.backtest.scores import Band, GapCheck, Link, SpreadFit
from sportstools.projections.sources import BASELINE, MODEL, SPREAD_SETTINGS
from sportstools.projections.spread import BASELINE_SPREAD_SCALE
from sportstools.sleeper.models import RosterSlots, ScoringSettings
from tests.backtest.builders import call, graded

GENERATED = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)
# Each source's spread setting, by its name in `spread.py`.
BASELINE_SETTING = SPREAD_SETTINGS[BASELINE]
MODEL_SETTING = SPREAD_SETTINGS[MODEL]
SETUP = Setup(
    seasons=[2025, 2026],
    scoring="standard, with 0.5 points for each reception",
    slots=RosterSlots(("QB", "RB", "FLEX"), bench=2),
    teams=12,
    leagues=5,
    seed=1,
    min_points=5.0,
    source=BASELINE,
)


def week(number: int) -> WeekReplay:
    players = (
        graded("qb", "QB", projected=20.0, spread=6.0, actual=26.0, week=number),
        graded("rb", "RB", projected=12.0, spread=5.0, actual=9.0, week=number),
        graded("wr", "WR", projected=3.0, spread=3.0, actual=14.0, week=number),
    )
    return WeekReplay(2026, number, players)


def report(setup: Setup = SETUP) -> BacktestReport:
    calls = [
        call(0.52, 1.0, 5),
        call(0.53, 0.0, 6),
        call(0.65, 1.0, 5, same_game=True),
        call(0.66, 1.0, 6, same_game=True),
        call(0.85, 1.0, 5),
        call(0.86, 0.0, 6),
    ]
    return build_report([week(5), week(6)], calls, setup, GENERATED)


def test_build_report_scores_the_calls_and_the_projections() -> None:
    built = report()

    assert (built.weeks, built.projections) == (2, 6)
    assert [(band.low, band.calls) for band in built.bands] == [(0.5, 2), (0.6, 2), (0.8, 2)]
    assert built.overall is not None
    assert built.overall.calls == 6
    assert built.same_game is not None
    assert built.same_game.calls == 2
    assert built.other_games is not None
    assert built.other_games.calls == 4
    assert built.brier == pytest.approx(
        (0.48**2 + 0.53**2 + 0.35**2 + 0.34**2 + 0.15**2 + 0.86**2) / 6
    )
    assert built.log_loss is not None
    assert built.calibration_gap is not None
    assert built.spread_fit is not None
    assert built.spread_fit.weeks == 2
    # The two calls stated at 80% or more are the ones whose gap is checked.
    assert built.gap is not None
    assert (built.gap.calls, built.gap.projected) == (2, 2.0)
    # The back and the receiver are teammates who could meet at the flex, in both weeks.
    assert built.link is not None
    assert built.teammates == built.link
    assert built.link.pairs == 2
    assert built.opponents is None
    # The receiver projected for 3 points is below the smallest size counted.
    assert [(row.position, row.players) for row in built.accuracy] == [
        ("QB", 2),
        ("RB", 2),
        ("All", 4),
    ]


def test_the_report_names_the_projection_source_replayed() -> None:
    text = render_text(report(replace(SETUP, source="model")))

    assert (
        "\nProjections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
    ) in text
    assert "<p>Projections: the usage model, built from" in render_html(
        report(replace(SETUP, source="model"))
    )


def test_the_setup_gives_the_spread_setting_of_the_source_replayed() -> None:
    model = render_text(report(setup=replace(SETUP, source=MODEL)))

    assert replace(SETUP, source=MODEL).applied_scale == 0.99
    assert SETUP.applied_scale == 1.06
    assert (
        "Spreads: the typical past miss times 0.99, the setting the weekly commands use with "
        "these projections (MODEL_SPREAD_SCALE).\n"
    ) in model
    assert "already hold the setting of 0.99 (MODEL_SPREAD_SCALE)" in model
    # A name with no setting of its own is graded at the typical miss itself.
    assert replace(SETUP, source="another").applied_scale == 1.0
    assert replace(SETUP, source="another").scale_setting == "no setting"


# The usage model's setting for a catch worth three quarters of a point.
BETWEEN = "between MODEL_SPREAD_SCALE and MODEL_FULL_POINT_SPREAD_SCALE, for 0.75 points a catch"


@pytest.mark.parametrize(
    ("weights", "applied", "setting"),
    [
        ({"rec": 0.5}, 0.99, "MODEL_SPREAD_SCALE"),
        ({}, 0.99, "MODEL_SPREAD_SCALE"),
        ({"rec": 1.0}, 1.03, "MODEL_FULL_POINT_SPREAD_SCALE"),
        ({"rec": 0.75}, 1.01, BETWEEN),
    ],
)
def test_the_setup_gives_the_spread_setting_for_what_a_catch_scores(
    weights: dict[str, float], applied: float, setting: str
) -> None:
    setup = replace(SETUP, source=MODEL, scoring_settings=ScoringSettings(weights))

    assert setup.applied_scale == pytest.approx(applied)
    assert setup.scale_setting == setting
    assert setup.other_scales() == []
    assert (
        f"Spreads: the typical past miss times {applied:.2f}, the setting the weekly commands "
        f"use with these projections ({setting}).\n"
    ) in render_text(report(setup))


def test_the_setup_names_the_players_a_bonus_for_their_catches_gives_another_setting() -> None:
    premium = ScoringSettings({"rec": 0.5, "bonus_rec_te": 0.5, "bonus_rec_rb": 0.5})
    slots = RosterSlots(("QB", "RB", "WR", "TE", "FLEX"), bench=2)
    setup = replace(SETUP, source=MODEL, scoring_settings=premium, slots=slots)

    assert setup.applied_scale == 0.99
    assert setup.other_scales() == [
        ("running backs and tight ends", pytest.approx(1.03), "MODEL_FULL_POINT_SPREAD_SCALE")
    ]
    text = render_text(report(setup))
    assert (
        "Spreads: the typical past miss times 0.99, the setting the weekly commands use with "
        "these projections (MODEL_SPREAD_SCALE), and 1.03 for running backs and tight ends "
        "(MODEL_FULL_POINT_SPREAD_SCALE).\n"
    ) in text
    assert (
        "The spreads used already hold the setting of 0.99 (MODEL_SPREAD_SCALE), and 1.03 for "
        "running backs and tight ends (MODEL_FULL_POINT_SPREAD_SCALE), so the setting that "
        "fits best is "
    ) in text
    # A bonus for a position the lineup does not start is not named, and the baseline has
    # one setting whatever a catch scores.
    assert replace(setup, slots=RosterSlots(("QB", "WR"), bench=2)).other_scales() == []
    assert replace(setup, source=BASELINE).other_scales() == []


def test_the_setup_names_the_setting_of_a_team_defence_it_starts() -> None:
    setup = replace(SETUP, slots=RosterSlots(("QB", "RB", "DEF"), bench=2))

    assert setup.applied_scale == BASELINE_SPREAD_SCALE
    assert setup.other_scales() == [("team defences", 1.0, "DEFENCE_SPREAD_SCALE")]
    assert (
        "these projections (BASELINE_SPREAD_SCALE), and 1.00 for team defences "
        "(DEFENCE_SPREAD_SCALE).\n"
    ) in render_text(report(setup))


def test_render_text() -> None:
    text = render_text(report())

    assert text.startswith(
        "Backtest of the projections and the start/sit confidence\n"
        "Seasons 2025 and 2026: 2 finished weeks replayed, 6 projections graded.\n"
        "Scoring: standard, with 0.5 points for each reception.\n"
        "Projections: the baseline, an average of each player's recent games.\n"
        "Made-up leagues: 5 a week, each of 12 teams starting QB, RB, FLEX with a bench of 2 "
        "(seed 1).\n"
        "Spreads: the typical past miss times 1.06, the setting the weekly commands use "
        "with these projections (BASELINE_SPREAD_SCALE).\n"
        "\n"
        "Start/sit calls: 6 graded\n"
        "  Stated          Calls   Average    Right   Difference      Verdict\n"
        "  50% to 55%          2     52.5%    50.0%   -2.5 ± 99.0     in line\n"
        "  60% to 70%          2     65.5%   100.0%   +34.5 ± 1.0     too cautious\n"
        "  80% to 90%          2     85.5%    50.0%   -35.5 ± 99.0    in line\n"
        "  All calls           6     67.8%    66.7%   -1.2 ± 66.3     in line\n"
        "\n"
        "  The calls said 67.8% on average and were right 66.7% of the time, which is in line "
        "with each other.\n"
        "  Brier score: 0.252. A 50% guess on every call scores 0.250, and lower is better.\n"
        "  Log loss: 0.731. A 50% guess scores 0.693.\n"
        "  Average gap between stated and right across the bands: 24.2 points.\n"
        "  Best-fitting spread: 0.66 times the spreads used, but these 2 weeks are too few "
        "to pin it down: spreads far narrower and far wider fit them about as well. The "
        "spreads used already hold the setting of 1.06 (BASELINE_SPREAD_SCALE), so the "
        "setting that fits best is 0.70, which says little yet.\n"
        "  Calls stated at 80% or more: across 2 calls the starter was projected 2.0 points "
        "ahead and finished 2.0 ahead (+0.0 ± 0.0), which is inside its margin, so the "
        "projected gaps held up.\n"
    )
    assert (
        "  Two players in the same game: 2 calls, stated 65.5%, right 100.0% "
        "(+34.5 ± 1.0, too cautious).\n"
        "  Two players in different games: 4 calls, stated 69.0%, right 50.0% "
        "(-19.0 ± 99.0, in line).\n"
        "  Link between two players in the same game: -0.32 ± 0.00 across 2 pairs who could "
        "meet in one call (teammates -0.32). 0 is no link, and 1 is two scores that rise "
        "and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK), and the setting "
        "that fits these pairs best is -0.32.\n"
        "\n"
        "Projections against results, for players projected for 5 points or more\n"
        "  Pos   Players  Projected  Scored   Bias  Typical miss  Average miss  Within 1"
        "  Within 2\n"
        "  QB          2       20.0    26.0   +6.0           6.0           6.0      100%"
        "      100%\n"
        "  RB          2       12.0     9.0   -3.0           3.0           3.0      100%"
        "      100%\n"
        "  All         4       16.0    17.5   +1.5           4.7           4.5      100%"
        "      100%\n"
    ) in text
    assert text.endswith(
        "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
        "Player ids: DynastyProcess."
    )
    assert "Your own rosters are not used" in text


def test_render_text_for_one_season_from_a_later_week_with_every_projection() -> None:
    setup = Setup([2026], "the rules of Synthetic League", SETUP.slots, 10, 1, 4, first_week=4)

    text = render_text(build_report([week(5)], [call(0.7, 1.0)], setup, GENERATED))

    assert "Season 2026, from week 4: 1 finished week replayed, 3 projections graded." in text
    assert "Scoring: the rules of Synthetic League." in text
    assert "Made-up leagues: 1 a week, each of 10 teams" in text
    assert (
        "  70% to 80%          1     70.0%   100.0%   +30.0           too few weeks to say" in text
    )
    assert "over too few weeks to say whether that gap is chance." in text
    assert "\nProjections against results\n" in text
    assert "  WR          1        3.0    14.0  +11.0" in text


def test_render_text_without_calls_or_projections() -> None:
    text = render_text(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED))

    assert "No start/sit call could be graded." in text
    assert "Brier" not in text
    assert "Projections against results" not in text


def test_score_lines_are_empty_without_calls() -> None:
    assert score_lines(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED)) == []


@pytest.mark.parametrize(
    ("items", "expected"),
    [([], ""), (["2026"], "2026"), (["a", "b"], "a and b"), (["a", "b", "c"], "a, b and c")],
)
def test_join(items: list[str], expected: str) -> None:
    assert join(items) == expected


def test_difference_is_in_percentage_points() -> None:
    assert difference(Band(0.6, 0.7, 10, 0.65, 0.6, 0.021)) == "-5.0 ± 2.1"
    assert difference(Band(0.6, 0.7, 10, 0.65, 0.7, None)) == "+5.0"


@pytest.mark.parametrize(
    ("right", "margin", "ending"),
    [
        (0.70, 0.02, "which is in line with each other."),
        (0.60, 0.02, "so the confidence figures ran too high."),
        (0.80, 0.02, "so the confidence figures ran too low."),
        (0.60, None, "over too few weeks to say whether that gap is chance."),
    ],
)
def test_headline(right: float, margin: float | None, ending: str) -> None:
    band = Band(0.0, 1.0, 500, 0.7, right, margin)

    assert headline(band) == (
        f"The calls said 70.0% on average and were right {right:.1%} of the time, {ending}"
    )


@pytest.mark.parametrize(
    ("scale", "ending"),
    [
        (1.03, "so the spreads are about the right size for these calls."),
        (0.96, "so the spreads are about the right size for these calls."),
        (1.2, "so the calls would have fitted best with every spread 20% wider."),
        (0.8, "so the calls would have fitted best with every spread 20% narrower."),
    ],
)
def test_spread_line_without_a_range(scale: float, ending: str) -> None:
    assert spread_line(SpreadFit(scale, None, 1), 1.0, MODEL_SETTING) == (
        f"Best-fitting spread: {scale:.2f} times the spreads used, {ending} "
        "The spreads used already hold the setting of 1.00 (MODEL_SPREAD_SCALE), so the "
        f"setting that fits these calls best is {scale:.2f}. These calls cannot say how "
        "steady that figure is."
    )


def test_spread_line_gives_the_setting_that_fits_best() -> None:
    # The fit is measured against spreads that already hold the setting, so the setting
    # that fits best is the two multiplied.
    assert (
        "of 1.06 (BASELINE_SPREAD_SCALE), so the setting that fits these calls best is "
        "1.06." in spread_line(SpreadFit(1.0, None, 1), 1.06, BASELINE_SETTING)
    )
    assert "calls best is 1.17." in spread_line(SpreadFit(1.1, None, 1), 1.06, BASELINE_SETTING)
    assert (
        "of 0.99 (MODEL_SPREAD_SCALE), so the setting that fits these calls best is "
        "0.89." in spread_line(SpreadFit(0.9, None, 1), 0.99, MODEL_SETTING)
    )


def test_spread_line_gives_the_range_the_weeks_allow() -> None:
    assert spread_line(SpreadFit(1.02, 1.04, 188), 1.06, BASELINE_SETTING) == (
        "Best-fitting spread: 1.02 times the spreads used. Anything from 0.98 to 1.06 fits "
        "these 188 weeks about as well, so the spreads are the right size as far as these "
        "weeks can tell. The spreads used already hold the setting of 1.06 "
        "(BASELINE_SPREAD_SCALE), so the setting that fits best is 1.08, and 1.04 to 1.12 "
        "would do about as well."
    )


def test_spread_line_says_what_narrows_a_wide_range() -> None:
    assert spread_line(SpreadFit(1.02, 1.09, 31), 1.06, BASELINE_SETTING) == (
        "Best-fitting spread: 1.02 times the spreads used. Anything from 0.94 to 1.11 fits "
        "these 31 weeks about as well, so the spreads are the right size as far as these "
        "weeks can tell. The spreads used already hold the setting of 1.06 "
        "(BASELINE_SPREAD_SCALE), so the setting that fits best is 1.08, and 0.99 to 1.18 "
        "would do about as well. "
        "That range is wide because the weeks are few: more seasons narrow it, and more "
        "leagues hardly do."
    )


@pytest.mark.parametrize(("scale", "wanted"), [(1.2, "wider"), (0.8, "narrower")])
def test_spread_line_says_when_the_spreads_used_are_outside_the_range(
    scale: float, wanted: str
) -> None:
    line = spread_line(SpreadFit(scale, 1.04, 188), 1.0, MODEL_SETTING)

    assert line == (
        f"Best-fitting spread: {scale:.2f} times the spreads used. Anything from "
        f"{scale / 1.04:.2f} to {scale * 1.04:.2f} fits these 188 weeks about as well, so "
        f"the calls would have fitted better with {wanted} spreads. The spreads used "
        "already hold the setting of 1.00 (MODEL_SPREAD_SCALE), so the setting that fits best "
        f"is {scale:.2f}, and {scale / 1.04:.2f} to {scale * 1.04:.2f} would do about as well."
    )


def test_spread_line_gives_the_setting_of_the_players_with_another() -> None:
    others = [("tight ends", 1.03, "MODEL_FULL_POINT_SPREAD_SCALE")]

    assert spread_line(SpreadFit(1.02, 1.04, 241), 0.99, MODEL_SETTING, others) == (
        "Best-fitting spread: 1.02 times the spreads used. Anything from 0.98 to 1.06 fits "
        "these 241 weeks about as well, so the spreads are the right size as far as these "
        "weeks can tell. The spreads used already hold the setting of 0.99 "
        "(MODEL_SPREAD_SCALE), and 1.03 for tight ends (MODEL_FULL_POINT_SPREAD_SCALE), so "
        "the setting that fits best is 1.01 (1.05 for tight ends), and 0.97 to 1.05 (1.01 to "
        "1.09 for tight ends) would do about as well. The figures for tight ends are their "
        "setting times the same multiple, since the calls are fitted together and not by "
        "position."
    )
    assert spread_line(SpreadFit(1.1, None, 1), 0.99, MODEL_SETTING, others).endswith(
        "so the setting that fits these calls best is 1.09 (1.13 for tight ends). These "
        "calls cannot say how steady that figure is. The figures for tight ends are their "
        "setting times the same multiple, since the calls are fitted together and not by "
        "position."
    )
    assert spread_line(SpreadFit(1.0, 1.6, 2), 0.99, MODEL_SETTING, others).endswith(
        "so the setting that fits best is 0.99 (1.03 for tight ends), which says little yet. "
        "The figures for tight ends are their setting times the same multiple, since the "
        "calls are fitted together and not by position."
    )
    # With two other settings, both are named.
    two = [*others, ("kickers", 1.01, "between")]
    assert spread_line(SpreadFit(1.02, 1.04, 241), 0.99, MODEL_SETTING, two).endswith(
        "The figures for tight ends and kickers are their setting times the same multiple, "
        "since the calls are fitted together and not by position."
    )
    # A wide range's note comes after it.
    assert spread_line(SpreadFit(0.82, 1.17, 17), 0.99, MODEL_SETTING, others).endswith(
        "not by position. That range is wide because the weeks are few: more seasons narrow "
        "it, and more leagues hardly do."
    )


@pytest.mark.parametrize("margin", [1.6, 65.0])
def test_spread_line_says_when_the_weeks_cannot_pin_the_fit_down(margin: float) -> None:
    # A range from well under the spreads used to well over them says nothing.
    assert spread_line(SpreadFit(1.0, margin, 2), 1.06, BASELINE_SETTING) == (
        "Best-fitting spread: 1.00 times the spreads used, but these 2 weeks are too few "
        "to pin it down: spreads far narrower and far wider fit them about as well. The "
        "spreads used already hold the setting of 1.06 (BASELINE_SPREAD_SCALE), so the "
        "setting that fits best is 1.06, which says little yet."
    )


GAP_START = (
    "Calls stated at 80% or more: across 4,321 calls the starter was projected 10.8 points "
    "ahead and finished"
)


def gap(starter: float, other: float, margin: float | None, calls: int = 4321) -> GapCheck:
    return GapCheck(0.8, calls, 10.8, starter, other, margin)


def test_the_gap_line_says_when_the_projected_gaps_held_up() -> None:
    assert gap_line(gap(-0.4, 0.1, 0.6)) == (
        f"{GAP_START} 10.3 ahead (-0.5 ± 0.6), which is inside its margin, so the projected "
        "gaps held up."
    )


def test_the_gap_line_says_when_the_gaps_were_projected_too_wide() -> None:
    assert gap_line(gap(-1.2, 0.2, 0.5)) == (
        f"{GAP_START} 9.4 ahead (-1.4 ± 0.5). The starter scored 1.2 points below his "
        "projection and the other player 0.2 points above his. So the gaps these calls rest "
        "on were projected too wide, which makes the calls too confident. That is a matter "
        "for the projections: a wider spread offsets it on average and does not cure it."
    )


def test_the_gap_line_says_when_the_gaps_were_projected_too_narrow() -> None:
    assert gap_line(gap(0.9, -0.3, 0.5)) == (
        f"{GAP_START} 12.0 ahead (+1.2 ± 0.5). The starter scored 0.9 points above his "
        "projection and the other player 0.3 points below his. So the gaps these calls rest "
        "on were projected too narrow, which makes the calls too cautious. That is a matter "
        "for the projections and not the spreads."
    )


def test_the_gap_line_needs_two_weeks_to_judge() -> None:
    assert gap_line(gap(-2.0, 0.0, None, calls=1)) == (
        "Calls stated at 80% or more: across 1 call the starter was projected 10.8 points "
        "ahead and finished 8.8 ahead (-2.0), over too few weeks to say whether that is "
        "chance."
    )


LINK_START = (
    "Link between two players in the same game: +0.01 ± 0.02 across 1,500 pairs who could "
    "meet in one call (teammates -0.03 and opponents +0.04). 0 is no link, and 1 is two "
    "scores that rise and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK)"
)
IN_LINE = Band(0.0, 1.0, 700, 0.62, 0.63, 0.03)
TOO_CAUTIOUS = Band(0.0, 1.0, 700, 0.62, 0.67, 0.03)


def linked(same_game: Band | None = IN_LINE, **links: Link | None) -> BacktestReport:
    """A report whose pairs measured a link close to none, unless other links are given."""
    measured: dict[str, Link | None] = {
        "link": Link(1500, 0.012, 0.016),
        "teammates": Link(700, -0.031, 0.02),
        "opponents": Link(800, 0.04, 0.02),
    }
    return replace(report(), same_game=same_game, **(measured | links))


def test_the_link_line_says_when_the_setting_fits() -> None:
    assert link_line(linked()) == f"{LINK_START}, which fits these pairs."
    assert link_line(linked(same_game=None)) == f"{LINK_START}, which fits these pairs."


@pytest.mark.parametrize("same_game", [TOO_CAUTIOUS, Band(0.0, 1.0, 700, 0.62, 0.57, 0.03)])
def test_the_link_line_says_when_the_link_is_not_why_same_game_calls_are_off(
    same_game: Band,
) -> None:
    assert link_line(linked(same_game)) == (
        f"{LINK_START}, which fits these pairs. So the link is not why the same-game calls "
        "above are outside their margin. They are few and change with the teams dealt: try "
        "more --leagues or another --seed before reading much into them."
    )


def test_the_link_line_names_the_setting_that_fits_best() -> None:
    line = link_line(linked(TOO_CAUTIOUS, link=Link(1500, 0.152, 0.03)))

    assert line is not None
    assert line.startswith("Link between two players in the same game: +0.15 ± 0.03 across")
    assert line.endswith(
        "The calls use a link of 0.00 (SAME_GAME_LINK), and the setting that fits these "
        "pairs best is +0.15."
    )


def test_the_link_line_is_measured_against_the_setting_in_use() -> None:
    setup = replace(SETUP, applied_link=0.15)

    built = linked(link=Link(1500, 0.152, 0.03), teammates=None, opponents=Link(800, 0.17, 0.03))
    line = link_line(replace(built, setup=setup))

    assert line is not None
    assert "one call (opponents +0.17). 0 is no link" in line
    assert line.endswith("The calls use a link of 0.15 (SAME_GAME_LINK), which fits these pairs.")


def test_the_link_line_says_when_teammates_and_opponents_pull_apart() -> None:
    line = link_line(linked(teammates=Link(700, -0.2, 0.03), opponents=Link(800, 0.21, 0.03)))

    assert line is not None
    assert "(teammates -0.20 and opponents +0.21)" in line
    assert line.endswith(
        "The calls use a link of 0.00 (SAME_GAME_LINK), which fits the pairs taken together "
        "but not the teammates and opponents alone, so one setting may not be enough for both."
    )
    # A part that is only just off, inside the tolerance, is no reason to say so.
    assert link_line(linked(teammates=Link(700, -0.045, 0.01))) == (
        f"{LINK_START.replace('-0.03', '-0.04')}, which fits these pairs."
    )


def test_the_link_line_with_too_few_weeks_for_a_margin() -> None:
    one_week = Link(1, 0.1, None)

    assert link_line(linked(link=one_week, teammates=one_week, opponents=None)) == (
        "Link between two players in the same game: +0.10 across 1 pair who could meet in "
        "one call (teammates +0.10). 0 is no link, and 1 is two scores that rise and fall "
        "as one. The calls use a link of 0.00 (SAME_GAME_LINK), and these are too few weeks "
        "to say whether that fits."
    )


def test_there_is_no_link_line_without_a_pair_to_measure() -> None:
    built = linked(link=None, teammates=None, opponents=None)

    assert link_line(built) is None
    assert not any(line.startswith("Link between") for line in score_lines(built))


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0.004, "+0.00"), (-0.004, "+0.00"), (-0.028, "-0.03"), (0.3, "+0.30"), (0.0, "+0.00")],
)
def test_signed_never_shows_a_zero_below_zero(value: float, expected: str) -> None:
    assert signed(value) == expected


def test_the_chart_places_each_band_against_the_even_line() -> None:
    svg = chart(
        [
            Band(0.5, 0.55, 40, 0.4, 0.4, 0.05),
            Band(0.9, 1.0, 40, 1.0, 1.0, None),
            Band(0.6, 0.7, 40, 0.7, 0.2, 0.05),
        ]
    )

    assert svg.startswith('<svg viewBox="0 0 320 320" role="img"')
    assert svg.endswith("</svg>")
    # The even line runs corner to corner, and a calibrated band sits on it.
    assert '<line class="even" x1="40.0" y1="280.0" x2="280.0" y2="40.0"/>' in svg
    assert '<circle class="band" cx="40.0" cy="280.0" r="4">' in svg
    assert '<circle class="band" cx="280.0" cy="40.0" r="4">' in svg
    # A band with a margin has a bar, and one off the chart is held at its edge.
    assert svg.count('<line class="band"') == 2
    assert '<circle class="band" cx="160.0" cy="280.0" r="4">' in svg
    assert "<title>60% to 70%: stated 70.0%, right 20.0%</title>" in svg
    assert svg.count("<circle") == 3


def test_render_html_is_one_page_that_loads_nothing() -> None:
    setup = Setup([2026], "the rules of <b>Rivals & Co</b>", SETUP.slots, 12, 5, 1, min_points=5.0)
    built = report(setup)

    page = render_html(built)

    assert page.startswith("<!doctype html>")
    assert "<title>Backtest of the projections and the start/sit confidence</title>" in page
    assert "Generated 2026-12-10 23:30 UTC." in page
    assert "<h2>Start/sit calls: 6 graded</h2>" in page
    assert "<svg " in page
    assert "<td>60% to 70%</td><td>2</td><td>65.5%</td><td>100.0%</td>" in page
    assert "<td>+34.5 ± 1.0</td><td>too cautious</td>" in page
    assert "<td>All calls</td><td>6</td>" in page
    assert "<li>Brier score: 0.252." in page
    assert "<li>Link between two players in the same game: -0.32 ± 0.00 across 2 pairs" in page
    assert (
        "<h2>Projections against results, for players projected for 5 points or more</h2>" in page
    )
    assert "<td>QB</td><td>2</td><td>20.0</td><td>26.0</td><td>+6.0</td>" in page
    assert "nflverse (CC BY 4.0)" in page
    # A league's name is escaped, and nothing is fetched from anywhere.
    assert "the rules of &lt;b&gt;Rivals &amp; Co&lt;/b&gt;" in page
    assert "<b>Rivals" not in page
    for loaded in ("http://", "https://", "<script", "<link", "<img", "@import", "url("):
        assert loaded not in page


def test_render_html_without_calls_or_projections() -> None:
    page = render_html(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED))

    assert "<p>No start/sit call could be graded.</p>" in page
    assert "<svg" not in page
    assert "Projections against results" not in page


def game(confidence: float, outcome: float, week: int = 5) -> GradedMatchup:
    """A made-up game in 2026, with a gap of 4 points and a spread of 12."""
    return GradedMatchup(2026, week, confidence, 4.0, 12.0, outcome)


def with_matchups() -> BacktestReport:
    games = [game(0.52, 1.0, 5), game(0.58, 0.0, 6), game(0.72, 1.0, 5), game(0.75, 1.0, 6)]
    return build_report([week(5), week(6)], [call(0.6, 1.0)], SETUP, GENERATED, games)


def test_build_report_scores_the_matchups() -> None:
    found = with_matchups()

    assert found.matchups is not None
    assert found.matchups.calls == 4
    assert found.matchups.stated == pytest.approx((0.52 + 0.58 + 0.72 + 0.75) / 4)
    assert found.matchups.right == pytest.approx(0.75)
    assert [band.calls for band in found.matchup_bands] == [1, 1, 2]
    assert found.matchup_brier == pytest.approx(
        ((0.52 - 1) ** 2 + 0.58**2 + (0.72 - 1) ** 2 + (0.75 - 1) ** 2) / 4
    )
    assert found.matchup_log_loss is not None
    assert found.matchup_spread_fit is not None


def test_a_report_without_matchups_has_no_matchups_section() -> None:
    found = report()

    assert found.matchups is None
    assert matchups_title(found) is None
    assert matchup_lines(found) == []
    assert "Chance to win a matchup" not in render_text(found)
    assert "Chance to win a matchup" not in render_html(found)


def test_render_text_and_html_show_the_matchups() -> None:
    found = with_matchups()
    text = render_text(found)
    page = render_html(found)

    assert matchups_title(found) == "Chance to win a matchup: 4 games graded"
    assert "\nChance to win a matchup: 4 games graded\n" in text
    assert "  All games" in text
    assert "<h2>Chance to win a matchup: 4 games graded</h2>" in page
    assert "<td>All games</td>" in page
    for line in matchup_lines(found):
        assert f"  {line}" in text
    assert "Kickers count, and team defences and defenders in a lineup that starts them" in text
    # The matchups come between the calls and the projections.
    assert (
        text.index("Start/sit calls")
        < text.index("Chance to win")
        < text.index("Projections against")
    )


@pytest.mark.parametrize(
    ("right", "margin", "ending"),
    [
        (0.6, 0.05, "which is in line with each other."),
        (0.5, 0.05, "so the chance to win ran too high for them."),
        (0.7, 0.05, "so the chance to win ran too low for them."),
        (0.7, None, "over too few weeks to say whether that gap is chance."),
    ],
)
def test_matchup_headline(right: float, margin: float | None, ending: str) -> None:
    band = Band(0.5, 1.0, 100, 0.6, right, margin)

    line = matchup_headline(band)

    assert line.startswith("The favourites were given 60.0% on average and won ")
    assert line.endswith(ending)


@pytest.mark.parametrize(
    ("fit", "ending"),
    [
        (SpreadFit(1.0, None, 1), "These games cannot say how steady that figure is."),
        (SpreadFit(1.0, 2.0, 3), "spreads far narrower and far wider fit them about as well."),
        (SpreadFit(1.05, 1.1, 30), "are the right size as far as these weeks can tell."),
        (SpreadFit(1.4, 1.1, 30), "so the games were less certain than the chance to win said."),
        (SpreadFit(0.7, 1.1, 30), "so the games were more certain than the chance to win said."),
    ],
)
def test_matchup_spread_line(fit: SpreadFit, ending: str) -> None:
    line = matchup_spread_line(fit)

    assert line.startswith(f"Best-fitting team spread: {fit.scale:.2f} times")
    assert line.endswith(ending)
