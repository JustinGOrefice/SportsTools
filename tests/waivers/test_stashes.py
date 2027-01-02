"""The stashes suggested between seasons in a dynasty league renewed for the next one. The
players are made up."""

from collections.abc import Collection, Sequence
from dataclasses import replace

from sportstools.lineup.playoffs import Out
from sportstools.lineup.report import html_prose
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from sportstools.sleeper.models import League
from sportstools.values.worth import Ended, LeagueValues, PlayerValue
from sportstools.waivers.pool import Spot, reserve_spots
from sportstools.waivers.report import (
    NO_BID,
    NO_DROP,
    NO_STASH,
    OUT_NO_BID,
    OUT_STASHES_NOTE,
    STASHES_INTRO,
    STASHES_NOTE,
    TeamWaivers,
    WaiverReport,
    heading,
    html_section,
    later_only,
    league_note,
    no_move,
    render_text,
)
from sportstools.waivers.stashes import find_stashes
from sportstools.waivers.targets import MAX_TARGETS, NO_PLAYERS, STASH_MARGIN, WaiverAdvice
from tests.fakes import league_json
from tests.lineup.builders import player, team_lineup

DYNASTY = League.model_validate(league_json(settings={"type": 2}))
COUNTED = "the seasons from 2027 on"
OVER = f"The 2026 season is over, so a move counts only {COUNTED}."
CAUTION = "The league's 2027 draft is not over."

PASSER, STARTER = player("Passer", "QB", 20.0), player("Starter", "WR", 12.0)
SCRUB, HURT = player("Scrub", "WR", 2.0), player("Hurt", "RB", 9.0)
ROOKIE = player("Rookie", "RB", 5.0)
LINEUP = team_lineup([("QB", PASSER), ("WR", STARTER), ("FLEX", None)], [SCRUB])


def worth(outlook: PlayerOutlook, later: float | None, rate: float = 10.0) -> PlayerValue:
    seasons = None if later is None else 4.25
    return PlayerValue(outlook, 0.0, 0, 0.0, rate, later, seasons)


# What the team's own players are worth later. Nobody is worth less than Scrub.
MINE = (worth(PASSER, 300.0), worth(STARTER, 60.0), worth(SCRUB, 3.0))


def free(count: int, first: float = 200.0) -> list[PlayerValue]:
    """Free agents worth 200 points later, then 190, and so on down."""
    return [
        worth(player(f"Free {number}", "WR", 8.0), first - 10.0 * number) for number in range(count)
    ]


def find(  # noqa: PLR0913 - the options are find_stashes', named
    found: Sequence[PlayerValue],
    lineup: TeamLineup = LINEUP,
    mine: Sequence[PlayerValue] = MINE,
    open_spots: int = 0,
    budget_left: int | None = None,
    *,
    reserve_spots: Sequence[Spot] = (),
    started: Collection[str] = (),
    in_season: bool = False,
) -> WaiverAdvice:
    values = LeagueValues((), 2, (*mine, *found), {}, True, None, Ended(2026, 18))
    pool = [value.player_id for value in found]
    return find_stashes(
        lineup,
        pool,
        values,
        OVER,
        counted=COUNTED,
        open_spots=open_spots,
        reserve_spots=reserve_spots,
        started=started,
        budget_left=budget_left,
        in_season=in_season,
    )


def moves(advice: WaiverAdvice) -> list[tuple[str, str | None, float]]:
    return [
        (target.player.name, target.drop.name if target.drop else None, target.later)
        for target in advice.targets
    ]


def report(advice: WaiverAdvice) -> str:
    entry = LeagueLineup(DYNASTY, LINEUP)
    return render_text(WaiverReport(2026, None, [TeamWaivers(entry, advice)], notes=()))


def test_the_best_free_agent_goes_with_the_player_worth_least() -> None:
    advice = find(free(3))

    # The third would be worth 180 for a passer worth 300.
    assert moves(advice) == [("Free 0", "Scrub", 197.0), ("Free 1", "Starter", 130.0)]
    assert [target.made for target in advice.targets] == [0, 1]
    assert all(target.stash and target.bid is None for target in advice.targets)
    assert (advice.weeks, advice.over, advice.counts_later) == ((), OVER, True)


def test_the_open_spots_go_first() -> None:
    advice = find(free(3), open_spots=2)

    assert moves(advice) == [
        ("Free 0", None, 200.0),
        ("Free 1", None, 190.0),
        ("Free 2", "Scrub", 177.0),
    ]


def test_the_reserve_spots_go_next_and_whoever_moves_there_is_not_dropped() -> None:
    injured = replace(HURT, injury_status="IR")
    lineup = team_lineup([("QB", PASSER), ("WR", STARTER)], [SCRUB, injured])
    # Hurt is worth least, so he would be the first drop.
    mine = (*MINE, worth(injured, 1.0))

    dropping = moves(find(free(3), lineup, mine, open_spots=1))
    moving = find(free(3), lineup, mine, open_spots=1, reserve_spots=[(lineup.bench[1],)])
    found, text = moves(moving), report(moving)

    assert dropping == [
        ("Free 0", None, 200.0),
        ("Free 1", "Hurt", 189.0),
        ("Free 2", "Scrub", 177.0),
    ]
    assert found == [
        ("Free 0", None, 200.0),
        ("Free 1", None, 190.0),
        ("Free 2", "Scrub", 177.0),
    ]
    assert [target.to_reserve for target in moving.targets] == [(), (lineup.bench[1],), ()]
    assert moving.targets[1].reasons[0] == "Counted with move 1 made first."
    assert moving.targets[1].reasons[-2:] == (
        "Hurt is listed IR, so he can go to an open reserve spot, and nobody has to be dropped.",
        (
            "Once he is fit he has to come off reserve, and somebody else has to go then, which is "
            "not counted."
        ),
    )
    assert (
        "    2. Add Free 1 (WR, KC), move Hurt (RB, KC) [IR] to reserve first: stash for later "
        "seasons, +190.0\n"
    ) in text


def test_the_one_reserve_spot_goes_to_who_cannot_be_the_drop() -> None:
    """With no later value Unknown is never the drop. Moving Cheap in his place would leave
    Starter as the one to drop."""
    league = League.model_validate(
        league_json(
            roster_positions=["QB", "WR", "BN", "BN"], settings={"type": 2, "reserve_slots": 1}
        )
    )
    cheap, unknown = (player(name, "RB", 9.0, injury_status="IR") for name in ("Cheap", "Unknown"))
    lineup = team_lineup([("QB", PASSER), ("WR", STARTER)], [cheap, unknown])
    mine = (worth(PASSER, 300.0), worth(STARTER, 60.0), worth(cheap, 5.0), worth(unknown, None))
    later = {value.player_id: value.later for value in mine if value.later is not None}

    spots = reserve_spots(league, lineup, later=later)
    found = moves(find(free(2), lineup, mine, reserve_spots=spots))

    assert spots == ((lineup.bench[1],),)
    assert found == [("Free 0", None, 200.0), ("Free 1", "Cheap", 185.0)]


def test_each_move_is_counted_with_the_moves_above_it_made() -> None:
    star, good = player("Star", "WR", 8.0), player("Good", "WR", 8.0)
    mine = (worth(PASSER, 300.0), worth(STARTER, 120.0), worth(SCRUB, 0.0))

    # Star for Starter and Good for Scrub would show 180 and 150, but the two together add 30
    # to Star for Scrub: Good for Starter, with move 1 made.
    assert moves(find([worth(star, 300.0), worth(good, 150.0)], mine=mine)) == [
        ("Star", "Scrub", 300.0)
    ]
    # Star for Scrub and Fair into the open spot would show 240 and 90, and add 30 the same way.
    fair, kept = player("Fair", "WR", 8.0), team_lineup([("QB", PASSER)], [SCRUB])
    found = [worth(star, 300.0), worth(fair, 90.0)]
    mine = (worth(PASSER, 300.0), worth(SCRUB, 60.0))
    assert moves(find(found, kept, mine, open_spots=1)) == [("Star", None, 300.0)]


def test_more_moves_of_the_margin_each_are_not_listed_for_less_in_all() -> None:
    star, weak = player("Star", "WR", 8.0), player("Weak", "WR", 8.0)
    mine = (worth(PASSER, 300.0), worth(STARTER, 230.0), worth(SCRUB, 0.0))

    # Star for Starter and Weak for Scrub would show 70 each, 140 in all.
    assert moves(find([worth(star, 300.0), worth(weak, 70.0)], mine=mine)) == [
        ("Star", "Scrub", 300.0)
    ]


def test_no_more_moves_are_listed_than_during_the_season() -> None:
    found = free(MAX_TARGETS + 2)
    advice = find(found, open_spots=MAX_TARGETS + 2)

    assert len(advice.targets) == MAX_TARGETS
    # The next would go into an open spot of his own and add more than a stash needs.
    left_off = found[MAX_TARGETS]
    assert (left_off.later or 0.0) >= STASH_MARGIN
    assert left_off.outlook not in [target.player for target in advice.targets]


def test_a_move_needs_what_a_stash_needs() -> None:
    enough = worth(player("Enough", "WR", 8.0), 3.0 + STASH_MARGIN)
    short = worth(player("Short", "WR", 8.0), 2.9 + STASH_MARGIN)

    assert moves(find([enough])) == [("Enough", "Scrub", STASH_MARGIN)]
    assert moves(find([short])) == []


def test_a_player_with_no_later_value_is_neither_picked_up_nor_dropped() -> None:
    unknown = worth(player("Unknown", "WR", 25.0), None)
    ageless = (worth(PASSER, 300.0), worth(STARTER, 60.0), worth(SCRUB, None))

    assert moves(find([unknown, *free(1)], mine=ageless)) == [("Free 0", "Starter", 140.0)]


def test_a_player_the_values_leave_out_is_not_the_drop() -> None:
    kept = team_lineup([("QB", PASSER)], [SCRUB, player("Defence", "DEF", 6.0)])

    assert moves(find(free(1), kept)) == [("Free 0", "Scrub", 197.0)]


def test_a_player_on_the_reserve_or_taxi_list_is_not_the_drop() -> None:
    stowed = replace(
        team_lineup([("QB", PASSER)], [STARTER]),
        reserve=team_lineup([], [HURT]).bench,
        taxi=team_lineup([], [ROOKIE]).bench,
    )
    mine = (worth(PASSER, 300.0), worth(STARTER, 60.0), worth(HURT, 0.0), worth(ROOKIE, 1.0))

    assert moves(find(free(1), stowed, mine)) == [("Free 0", "Starter", 140.0)]


def test_a_player_whose_game_has_started_is_not_the_drop() -> None:
    found = moves(find(free(2), started=[SCRUB.player_id]))

    # Scrub is worth least, and Passer more than the second free agent.
    assert found == [("Free 0", "Starter", 140.0)]


def test_with_nobody_to_drop_and_no_open_spot_there_is_no_move() -> None:
    assert moves(find(free(2), mine=())) == []


def test_no_move_is_laid_to_the_games_that_have_started_only_where_they_are_why() -> None:
    everyone = [PASSER.player_id, STARTER.player_id, SCRUB.player_id]
    waiting = find(free(1), started=everyone, in_season=True)
    # Passer, worth more than the free agent, is the one who has yet to play.
    partly = find(free(1), started=everyone[1:], in_season=True)
    # Nobody here is worth 60 points more than Scrub.
    poor = find(free(1, first=62.0), started=everyone, in_season=True)
    nobody = find([], started=everyone, in_season=True)
    moving = find(free(1), started=[SCRUB.player_id], in_season=True)

    without = (waiting, partly, poor, nobody)
    said = [no_move(advice) for advice in without]
    listed = [moves(advice) for advice in without]

    assert listed == [[], [], [], []]
    assert said == [
        f"{OVER} {NO_DROP}",
        f"{OVER} {NO_DROP}",
        f"{OVER} {NO_STASH}",
        f"{OVER} {NO_STASH}",
    ]
    assert moving.held is False
    assert NO_DROP == (
        "No move for now: each player of yours you would drop for somebody worth at least 60 "
        "points more in those seasons has started his game this week, so he is not the drop."
    )


def test_during_the_season_a_stash_s_points_a_game_are_his_projection() -> None:
    between = find(free(1)).targets[0].reasons
    during = find(free(1), in_season=True).targets[0].reasons

    rest = "and players of his position and age go on to play 4.2 more seasons on average."
    assert f"He scores 10.0 points in an average game, {rest}" in between
    assert (
        "He is projected to score 10.0 points in a game he plays, on average over the weeks "
        f"left, {rest}"
    ) in during


def test_of_two_worth_the_same_the_one_who_scores_less_is_dropped() -> None:
    low, high = player("Zed", "WR", 1.0), player("Abe", "WR", 6.0)
    mine = (worth(high, 0.0, rate=6.0), worth(low, 0.0, rate=1.0))

    assert moves(find(free(1), team_lineup([], [high, low]), mine)) == [("Free 0", "Zed", 200.0)]


def test_a_team_without_players_is_told_so() -> None:
    advice = find(free(2), team_lineup([("QB", None)], []), open_spots=5)

    assert (advice.targets, advice.note, no_move(advice)) == ((), NO_PLAYERS, NO_PLAYERS)
    assert heading(advice) == "Waiver targets"


def test_the_reasons_say_what_both_players_are_worth() -> None:
    first, second = find(free(2)).targets

    assert first.reasons == (
        (
            "Over the seasons from 2027 on: Free 0 is worth 200.0 points over a replacement "
            "player, and Scrub 3.0 (+197.0)."
        ),
        (
            "He scores 10.0 points in an average game, and players of his position and age go on "
            "to play 4.2 more seasons on average."
        ),
    )
    assert second.reasons[0] == "Counted with move 1 made first."
    alone = find(free(1), open_spots=1).targets[0]
    assert alone.reasons[0] == (
        "Over the seasons from 2027 on: Free 0 is worth 200.0 points over a replacement player "
        "(+200.0)."
    )


def test_the_report_says_the_season_is_over_and_lists_the_stashes() -> None:
    text = report(find(free(1)))

    assert text.startswith(
        "Synthetic League (2026): Synthetic Squad\n"
        f"  {OVER}\n"
        "  Stashes for later seasons\n"
        "    1. Add Free 0 (WR, KC), drop Scrub (WR, KC): stash for later seasons, +197.0\n"
        "         - Over the seasons from 2027 on: Free 0 is worth 200.0 points"
    )
    assert f"  {STASHES_NOTE}\n" in text
    assert "week" not in text


def test_the_report_says_why_the_moves_may_have_to_wait() -> None:
    advice = replace(find(free(1)), caution=CAUTION)

    assert report(advice).split("\n")[1:4] == [
        f"  {OVER}",
        f"  {CAUTION}",
        "  Stashes for later seasons",
    ]
    assert html_section(DYNASTY, advice).startswith(
        "<h3>Stashes for later seasons</h3>\n"
        f'<p class="soft">{html_prose(f"{OVER} {CAUTION} {STASHES_INTRO}")}</p>\n'
    )


def test_the_report_says_when_there_is_no_stash() -> None:
    advice = find([])

    assert report(advice).split("\n")[1] == f"  {OVER} {NO_STASH}"
    assert STASHES_NOTE not in report(advice)
    assert html_section(DYNASTY, advice) == (
        f"<h3>Stashes for later seasons</h3>\n<p>{html_prose(OVER)} {NO_STASH}</p>"
    )


def test_a_roster_that_locks_is_said_where_there_is_no_stash_too() -> None:
    advice = replace(find([]), lock="Sleeper locks your roster.")

    shown = no_move(advice)

    assert shown == f"{OVER} Sleeper locks your roster. {NO_STASH}"


def test_a_league_with_a_budget_is_told_why_there_is_no_bid() -> None:
    assert NO_BID == (
        "No bid is suggested, because a bid goes by the points a move adds in a season's weeks, "
        "and none is counted between seasons."
    )
    assert league_note(DYNASTY, find(free(1))) == STASHES_NOTE
    assert league_note(DYNASTY, find(free(1), budget_left=0)) == f"{STASHES_NOTE} {NO_BID}"


def test_during_the_season_the_notes_say_that_none_of_its_weeks_counts_for_the_team() -> None:
    advice = find(free(1), in_season=True)
    found = league_note(DYNASTY, advice)
    with_budget = league_note(DYNASTY, find(free(1), budget_left=63, in_season=True))

    assert found == OUT_STASHES_NOTE
    assert with_budget == f"{OUT_STASHES_NOTE} {OUT_NO_BID}"
    # The same as between seasons but for why, and who else is never the drop.
    rest = STASHES_NOTE.removeprefix("This is a dynasty league between seasons")
    assert (
        f"This is a dynasty league{rest[:-1]}, nor is one whose game this week has started."
    ) == OUT_STASHES_NOTE
    assert OUT_NO_BID == (
        "No bid is suggested, because a bid goes by the points a move adds in a season's weeks, "
        "and no week left of this season counts for your team."
    )
    lines = [later_only(out, COUNTED) for out in (Out.PLAYOFFS, Out.PLACES)]
    assert lines == [
        (
            "Your team can no longer make the playoffs, so a move counts only the seasons from "
            "2027 on."
        ),
        (
            "Your team can no longer play for first, second or third place, so a move counts "
            "only the seasons from 2027 on."
        ),
    ]


def test_the_note_leaves_the_seasons_counted_to_the_line_above() -> None:
    assert league_note(DYNASTY, replace(find(free(1)), later_cap=2)) == STASHES_NOTE


def test_the_page_shows_each_stash_as_a_card() -> None:
    section = html_section(DYNASTY, find(free(1)))

    assert section.startswith(
        "<h3>Stashes for later seasons</h3>\n"
        f'<p class="soft">{html_prose(OVER)} {STASHES_INTRO}</p>\n'
    )
    assert "Add 1" in section
    figures = "stash for later seasons, +197.0"
    assert f'<span class="figures">{figures}</span>' in section
    assert f'<p class="soft">{html_prose(STASHES_NOTE)}</p>' in section
