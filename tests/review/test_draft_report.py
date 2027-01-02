"""The draft review's wording, on made-up picks."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from sportstools.review.draft import Alternative, DraftSummary, GradedPick, Outcome, Pick
from sportstools.review.draft_report import (
    CARRIED_OVER_NOTE,
    KEEPER_NOTE,
    LATER_KEEPER_NOTE,
    NOT_VALUED,
    describe_alternative,
    describe_draft,
    hindsight_line,
    keeper_note,
    label,
    late_line,
    ordinal,
    pick_row,
    rate_line,
    render_text,
    spread_line,
    summary_lines,
    team_lines,
    title,
    today_basis,
    today_cells,
    today_line,
    today_rows,
    trades_line,
)
from sportstools.review.draft_review import AUCTION, DraftReview, DraftsReview, TeamDrafts
from sportstools.review.layout import draft_layout
from sportstools.review.today import DraftWorths, PickWorth
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import Draft, League
from sportstools.waivers.report import unread_line
from tests.fakes import league_json


def league_json_model(**settings: Any) -> League:
    return League.model_validate(league_json(settings=settings))


def graded(
    name: str = "Wade Receiver",
    position: str | None = "WR",
    points: float | None = 245.0,
    round_number: int = 1,
    *,
    going_rate: float | None = None,
    **fields: Any,
) -> GradedPick:
    outcome = None
    if points is not None and position is not None:
        outcome = Outcome("103", name, position, points, 14)
    pick = Pick(
        pick_no=1,
        round=round_number,
        slot=5,
        drafter="me",
        name=name,
        position=position,
        outcome=outcome,
        keeper=fields.pop("keeper", False),
        traded_from=fields.pop("traded_from", None),
    )
    return GradedPick(pick, going_rate, **fields)


def summary(**fields: Any) -> DraftSummary:
    """A made-up draft of 14 picks, 172.92 points behind the going rate."""
    values: dict[str, Any] = {
        "picks": 14,
        "rated": 14,
        "points": 1490.42,
        "going_rate": 1663.34,
        "ahead": 7,
        "behind": 7,
        "best": graded("Late Passer", "QB", 238.2, 14, going_rate=179.91),
        "worst": graded("Hurt Runner", "RB", 21.1, 2, going_rate=166.21),
        "rank": 10,
        "drafters": 12,
        "graded": 14,
        "unbeaten": 3,
    }
    return DraftSummary(**(values | fields))


def draft(**fields: Any) -> Draft:
    values: dict[str, Any] = {
        "draft_id": "1",
        "type": "snake",
        "status": "complete",
        "settings": {"rounds": 14, "teams": 12},
    }
    return Draft.model_validate(values | fields)


def test_the_title_names_the_season() -> None:
    assert title(DraftsReview(2026, [1, 2], [])) == "Review of your teams' picks in the 2026 drafts"


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (1, "1st"),
        (2, "2nd"),
        (3, "3rd"),
        (4, "4th"),
        (10, "10th"),
        (11, "11th"),
        (12, "12th"),
        (13, "13th"),
        (21, "21st"),
        (22, "22nd"),
        (103, "103rd"),
        (111, "111th"),
    ],
)
def test_a_place_in_an_order(number: int, expected: str) -> None:
    assert ordinal(number) == expected


def test_a_draft_is_described_by_its_kind_and_size() -> None:
    assert describe_draft(DraftReview(draft())) == "A snake draft of 14 rounds and 12 teams."
    assert describe_draft(DraftReview(draft(type="auction"))) == (
        "An auction draft of 14 rounds and 12 teams."
    )
    assert describe_draft(DraftReview(draft(type=None, settings={"rounds": 1, "teams": 1}))) == (
        "A draft of 1 round and 1 team."
    )
    assert describe_draft(DraftReview(draft(type="linear", settings={}))) == "A linear draft."


def test_the_picks_against_their_going_rates() -> None:
    assert rate_line(summary()) == (
        "Your team made 14 picks. They have scored 1,490.42 points where the going rate comes to "
        "1,663.34, so they are 172.92 behind it. That is 10th of the 12 teams."
    )
    assert rate_line(summary(rated=12, points=1700.0, rank=1)) == (
        "Your team made 14 picks. The 12 with a going rate have scored 1,700.00 points where the "
        "going rate comes to 1,663.34, so they are 36.66 ahead of it. That is 1st of the 12 "
        "teams."
    )
    assert rate_line(summary(points=1663.34)).endswith(
        "where the going rate comes to 1,663.34, which is level with it. That is 10th of the "
        "12 teams."
    )


def test_one_rated_pick_is_spoken_of_as_one() -> None:
    assert rate_line(summary(rated=1, points=50.0, going_rate=38.0, rank=3, drafters=8)) == (
        "Your team made 14 picks. The one with a going rate has scored 50.00 points where the "
        "going rate is 38.00, so it is 12.00 ahead of it. That is 3rd of the 8 teams."
    )
    assert rate_line(summary(picks=1, rated=1, points=50.0, going_rate=38.0)).startswith(
        "Your team made 1 pick. It has scored 50.00 points where the going rate is 38.00, so it is "
    )


def test_picks_without_a_going_rate_or_a_league_to_be_placed_in() -> None:
    assert rate_line(summary(rated=0, rank=None)) == (
        "Your team made 14 picks. None has a going rate to be set against."
    )
    # A place among one drafter says nothing.
    assert rate_line(summary(rank=1, drafters=1)).endswith("so they are 172.92 behind it.")
    assert rate_line(summary(rank=None)).endswith("so they are 172.92 behind it.")


def test_a_team_that_made_no_pick() -> None:
    assert rate_line(summary(picks=0, rated=0, rank=None)) == "Your team made no pick."


def test_the_picks_a_team_traded_for_and_traded_away() -> None:
    own = graded()
    acquired = graded("Wire Wonder", traded_from="rival")
    away = graded("Last Man", traded_from="me")

    def line(picks: tuple[GradedPick, ...], traded_away: tuple[GradedPick, ...] = ()) -> str | None:
        return trades_line(DraftReview(draft(), picks, summary(), traded_away=traded_away))

    assert line((own, acquired), (away,)) == (
        "Your team made 1 of those picks with a pick it traded for, and traded 1 pick of its "
        "own away."
    )
    assert line((own, acquired, acquired), (away, away)) == (
        "Your team made 2 of those picks with picks it traded for, and traded 2 picks of its "
        "own away."
    )
    assert line((own, acquired)) == "Your team made 1 of those picks with a pick it traded for."
    assert line((own,), (away, away)) == "Your team traded 2 picks of its own away."
    assert line((own,)) is None


def test_a_pick_the_team_traded_for_is_marked_in_its_own_table() -> None:
    acquired = graded(traded_from="rival")

    assert label(graded()) == "1.05"
    assert label(graded(), mark_trades=True) == "1.05"
    assert label(acquired, mark_trades=True) == "1.05*"
    # Among the picks traded away every row is one, so none is marked.
    assert label(acquired) == "1.05"
    assert pick_row(acquired, mark_trades=True).startswith("  1.05*  Wade Receiver (WR)")
    assert pick_row(acquired).startswith("  1.05   Wade Receiver (WR)")


def test_how_the_picks_are_spread_around_the_going_rate() -> None:
    assert spread_line(summary()) == (
        "7 beat the going rate and 7 fell short of it. The best against it was Late Passer in "
        "round 14 (+58.29), and the worst Hurt Runner in round 2 (-145.11)."
    )
    # One rated pick is covered by the line before, and none has nothing to say.
    assert spread_line(summary(rated=1)) is None
    assert spread_line(summary(rated=0, best=None, worst=None)) is None


def test_the_picks_with_the_results_in_hand() -> None:
    board = "a player of the same position still on the board"

    assert hindsight_line(summary()) == (
        "With the results in hand, 3 of your 14 graded picks were the best left at their "
        f"position, and {board} outscored the other 11."
    )
    assert hindsight_line(summary(unbeaten=1)) == (
        "With the results in hand, 1 of your 14 graded picks was the best left at its "
        f"position, and {board} outscored the other 13."
    )
    assert hindsight_line(summary(unbeaten=0)) == (
        f"With the results in hand, {board} outscored each of your 14 graded picks."
    )
    assert hindsight_line(summary(unbeaten=14)) == (
        "With the results in hand, no player of the same position still on the board "
        "outscored any of your 14 graded picks."
    )
    assert hindsight_line(summary(graded=1, unbeaten=1)) == (
        "With the results in hand, no player of the same position still on the board "
        "outscored your graded pick."
    )
    assert hindsight_line(summary(graded=1, unbeaten=0)) == (
        f"With the results in hand, {board} outscored your graded pick."
    )
    assert hindsight_line(summary(graded=0, unbeaten=0)) is None


def test_a_draft_in_a_few_sentences() -> None:
    review = DraftReview(draft(), (graded(),), summary())

    lines = summary_lines(review)

    assert lines[0] == "A snake draft of 14 rounds and 12 teams."
    assert lines[1].startswith("Your team made 14 picks.")
    assert lines[2].startswith("7 beat the going rate")
    assert lines[3].startswith("With the results in hand,")
    assert len(lines) == 4
    # A league whose rosters carry over says what counts as still on the board.
    carried = DraftReview(draft(), (graded(),), summary(), carried_over=True)
    assert summary_lines(carried) == [*lines, CARRIED_OVER_NOTE]
    # With one rated pick there is no spread to give.
    assert len(summary_lines(DraftReview(draft(), (graded(),), summary(rated=1)))) == 3
    # The trades come straight after the picks they are about.
    traded = DraftReview(draft(), (graded(traded_from="rival"),), summary())
    assert summary_lines(traded)[2] == (
        "Your team made 1 of those picks with a pick it traded for."
    )


def test_a_draft_held_during_the_season_says_which_weeks_count() -> None:
    late = DraftReview(draft(), (graded(),), summary(), late_weeks=(4, 5, 6))
    last = DraftReview(draft(), (graded(),), summary(), late_weeks=(14,))

    assert late_line(late) == (
        "It ended after the season had begun, so its picks are graded on weeks 4 to 6 only."
    )
    assert late_line(last) == (
        "It ended after the season had begun, so its picks are graded on week 14 only."
    )
    assert late_line(DraftReview(draft(), (graded(),), summary())) is None
    # The line comes straight after the draft's description.
    assert summary_lines(late)[:2] == ["A snake draft of 14 rounds and 12 teams.", late_line(late)]


def test_a_league_whose_last_week_came_first_says_from_when_nothing_is_graded() -> None:
    entry = LeagueLineup(league_json_model(), None)
    ended = TeamDrafts(entry, (DraftReview(draft(), (graded(),), summary()),), last_week=13)
    line = "This league's last week was week 13, so nothing after it is graded here."

    assert team_lines(ended) == [line]
    assert team_lines(replace(ended, last_week=None)) == []
    text = render_text(DraftsReview(2026, list(range(1, 15)), [ended]))
    assert (
        "Synthetic League (2026)\n"
        "  This league's last week was week 13, so nothing after it is graded here.\n\n"
        "  A snake draft of 14 rounds and 12 teams."
    ) in text
    # The page says it above the league's drafts.
    (team,) = draft_layout(DraftsReview(2026, list(range(1, 15)), [ended])).teams
    assert team.summary == [line]


def test_a_draft_that_is_not_reviewed_says_why() -> None:
    review = DraftReview(draft(type="auction"), skipped=AUCTION)

    assert summary_lines(review) == ["An auction draft of 14 rounds and 12 teams.", AUCTION]


def test_the_best_player_still_on_the_board() -> None:
    player = Outcome("204", "Sore Catcher", "WR", 336.0, 14)

    assert describe_alternative(Alternative(player, 1, 2), 0) == "Sore Catcher 336.00, picked 1.02"
    assert describe_alternative(Alternative(player, 12, 11), 1) == (
        "Sore Catcher 336.00, picked 12.11, and 1 other scored more too"
    )
    assert describe_alternative(Alternative(player), 22) == (
        "Sore Catcher 336.00, not drafted, and 22 others scored more too"
    )


def test_a_pick_as_a_row_of_the_table() -> None:
    better = Alternative(Outcome("204", "Sore Catcher", "WR", 336.0, 14), 1, 2)
    start = "  1.05   Wade Receiver (WR)                "

    assert pick_row(graded(going_rate=249.67, outscored_by=2, best_available=better)) == (
        f"{start}   245.00     14      249.67       -4.67  "
        "Sore Catcher 336.00, picked 1.02, and 1 other scored more too"
    )
    # Too few players of his position were picked for a going rate.
    assert pick_row(graded()) == (
        f"{start}   245.00     14                          nobody scored more"
    )
    assert pick_row(graded(keeper=True)) == (
        f"{start}   245.00     14  kept from last season, so not picked from the board"
    )
    assert pick_row(graded("Detroit Lions", "DEF", None)) == (
        "  1.05   Detroit Lions (DEF)               no statistics for his position"
    )
    assert pick_row(graded("Unknown player 9", None, None)) == (
        "  1.05   Unknown player 9                  no statistics for his position"
    )


def numbered(pick_no: int, name: str, **fields: Any) -> GradedPick:
    """A graded pick with its own number in the draft."""
    found = graded(name, **fields)
    return replace(found, pick=replace(found.pick, pick_no=pick_no))


def worthed(picks: Sequence[GradedPick], *worths: PickWorth, **fields: Any) -> DraftReview:
    """A draft of `picks`, each on draft day against today."""
    found = {pick.pick.pick_no: worth for pick, worth in zip(picks, worths, strict=True)}
    return DraftReview(draft(), tuple(picks), summary(), worths=DraftWorths(found, **fields))


def test_the_picks_on_draft_day_against_today_are_added_up() -> None:
    picks = [numbered(1, "Wade Receiver"), numbered(2, "Flex Option"), numbered(3, "Spare")]
    review = worthed(picks, PickWorth(40.0, 52.5), PickWorth(30.0, 10.0), PickWorth(5.0, 5.0))

    assert today_line(review) == (
        "On draft day your picks' places were worth 75.00, and the players are worth 67.50 "
        "today: -7.50. The one that rose most was Wade Receiver (+12.50), and the one that "
        "fell most was Flex Option (-20.00)."
    )


def test_only_the_picks_with_both_worths_are_added_up() -> None:
    picks = [numbered(1, "Wade Receiver"), numbered(2, "Kept"), numbered(3, "Spare")]
    review = worthed(picks, PickWorth(40.0, 52.5), PickWorth(None, 9.0), PickWorth(5.0, 6.0))

    assert today_line(review) == (
        "On draft day the places of 2 of your picks were worth 45.00, and the players are worth "
        "58.50 today: +13.50. The one that rose most was Wade Receiver (+12.50)."
    )


def test_one_pick_on_draft_day_against_today() -> None:
    review = worthed([numbered(1, "Wade Receiver")], PickWorth(40.0, 40.0))

    assert today_line(review) == (
        "On draft day your pick's place was worth 40.00, and the player is worth 40.00 today: "
        "level."
    )


def test_picks_that_neither_rose_nor_fell() -> None:
    picks = [numbered(1, "Wade Receiver"), numbered(2, "Flex Option")]
    review = worthed(picks, PickWorth(40.0, 40.0), PickWorth(3.0, 3.0))

    line = today_line(review)
    assert line is not None
    assert line.endswith("today: level.")


def test_no_line_without_a_worth_today() -> None:
    assert today_line(DraftReview(draft(), (graded(),), summary())) is None
    assert today_line(worthed([numbered(1, "Gone")], PickWorth(10.0, None))) is None


def test_how_draft_day_and_today_are_measured() -> None:
    assert today_basis(DraftWorths({})) == (
        "Today is what the player is worth over a replacement player for the rest of this "
        "season, by the tool's values. Draft day is what the pick's place at the position is "
        "worth today: the third running back taken is set against today's third most valuable "
        "running back."
    )
    assert today_basis(DraftWorths({}, rookie=True, counts_later=True)) == (
        "Today is what the player is worth over a replacement player for the rest of this "
        "season and the seasons after it, by the tool's values. Draft day is what the rookies "
        "taken with that number of pick went on to add, on the same scale."
    )
    assert today_basis(DraftWorths({}, counts_later=True, ended=True)).startswith(
        "Today is what the player is worth over a replacement player in the seasons after this "
        "one, by the tool's values."
    )
    assert today_basis(DraftWorths({}, unread_week=15)) == (
        f"{today_basis(DraftWorths({}))} {unread_line(15)}"
    )


def test_a_pick_on_draft_day_against_today_as_cells() -> None:
    pick = numbered(4, "Wade Receiver", traded_from="rival")
    kept = numbered(5, "Old Hand", keeper=True)

    assert today_cells(pick, PickWorth(26.65, 10.4), mark_trades=True) == (
        "1.05*",
        "Wade Receiver (WR)",
        "26.65",
        "10.40",
        "-16.25",
    )
    assert today_cells(kept, PickWorth(None, None)) == (
        "1.05",
        "Old Hand (WR)",
        "kept",
        NOT_VALUED,
        "",
    )
    assert today_cells(pick, PickWorth(None, 3.0))[2:] == ("", "3.00", "")
    review = worthed([pick, kept], PickWorth(26.65, 10.4), PickWorth(None, None))
    assert [row[0] for row in today_rows(review)] == ["1.05*", "1.05"]
    assert today_rows(DraftReview(draft(), (pick,), summary())) == []


def test_a_keeper_league_s_closing_note_says_what_draft_day_against_today_counts() -> None:
    dynasty = LeagueLineup(league_json_model(type=2), None)
    redraft = LeagueLineup(league_json_model(type=0), None)
    later = worthed([numbered(1, "Wade Receiver")], PickWorth(1.0, 2.0), counts_later=True)
    season = worthed([numbered(1, "Wade Receiver")], PickWorth(1.0, 2.0))

    assert keeper_note(TeamDrafts(dynasty, (later,))) == LATER_KEEPER_NOTE
    assert keeper_note(TeamDrafts(dynasty, (season,))) == KEEPER_NOTE
    assert keeper_note(TeamDrafts(redraft, (later,))) is None
