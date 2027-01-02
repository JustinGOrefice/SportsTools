from collections.abc import Sequence
from dataclasses import replace

import pytest

from sportstools.lineup.playoffs import Out
from sportstools.lineup.report import html_prose
from sportstools.places import COMMANDS, WEB_APP
from sportstools.projections.baseline import Baseline
from sportstools.projections.model import UsageModel
from sportstools.sleeper.lineup import LeagueLineup, LineupPlayer, TeamLineup
from sportstools.sleeper.models import League
from sportstools.waivers.pool import Spot
from sportstools.waivers.report import (
    CHECKS,
    DYNASTY_INTRO,
    DYNASTY_NOTE,
    FOOTNOTES,
    INTRO,
    KEEPER_NOTE,
    LAST_WEEK_BID,
    MODEL_ROLE_NOTE,
    NO_MOVE,
    NO_MOVE_LOCKED,
    ROLE_NOTE,
    ROOM_NOT_COUNTED,
    TeamWaivers,
    WaiverReport,
    chance_range,
    chances_in_weeks,
    checks,
    describe_bid,
    describe_move,
    dynasty_note,
    footnotes_for,
    heading,
    html_section,
    idle_line,
    intro,
    league_note,
    no_move,
    no_moves,
    render_text,
    rests_on_later_cuts,
    roster_locked,
    roster_will_lock,
    still_in_line,
    verdict,
    weeks_label,
)
from sportstools.waivers.targets import (
    PastClaims,
    Priority,
    WaiverAdvice,
    WeekOutlooks,
    find_targets,
)
from tests.fakes import league_json, standard_dataset
from tests.lineup.builders import BEFORE, player, team_lineup

LEAGUE = League.model_validate(league_json())
DYNASTY = League.model_validate(league_json(settings={"type": 2}))

FOOTER = (
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown, counting what your bench saves when a starter misses a game. The moves "
    "fit on your roster together: each is counted with the moves above it made first, so no "
    "two drop the same player or fill the same open roster spot, and a move that no longer "
    "adds points once they are made is left out.\n"
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, except a stash in a dynasty league, so no move is a normal "
    "result.\n"
    "These figures are estimates. `sportstools backtest` checks the projections behind them "
    "against past seasons, but not the waiver percentages or the bids.\n"
    "In each week after this one, a quarterback, running back, receiver, tight end or "
    "individual defender in your lineup misses his game about 1 time in 18 a week ahead and "
    "about 1 in 4 three months ahead, and a kicker about 1 in 70 and 1 in 8, whatever the "
    "reason, as measured on past seasons. A move's points count what your bench saves when "
    "that happens, so a drop who would fill in costs points and a pickup who would sit can add "
    "them. Players missing the same week are counted together, however many there are, or two "
    "at a time in a league whose flex slots overlap. A team defense always plays, so it never "
    "counts as cover.\n"
    "A bid is a rule of thumb from the size of the gain this season: at most half of the "
    "budget you have left, or all of it in the league's last week, since the budget is taken "
    "to start again each season, which Sleeper leaves to the commissioner. Each move's bid is "
    "from your whole budget, so together they can come to more than you have, since not "
    "every claim wins. Sleeper's help pages say it settles the claimed players from the "
    "highest bid down, and that a claim is invalid when you do not have enough budget for "
    "it. So a move lower in this list that bids more than one above it is settled first. A "
    "bid is at most a dollar over the most any other team with players and a manager has "
    "left, from Sleeper's own figure for what each team has used. It knows nothing about the "
    "seasons after this one. Each bid's line says how it compares with this season's claims "
    "in your league that another team also bid on, at the player's position once it has 5 "
    "of them, or else at any position, but the bid does not change with them. A bid equal to "
    "a winning bid does not count as beating it, since Sleeper's transactions do not say how "
    "a tie was settled.\n"
    "In a league without a waiver budget, each move says where you stand in Sleeper's "
    "waiver order and how many of this season's claims at the player's position, or at any "
    "position, had another team claiming the same player. Sleeper's help pages say that "
    "with rolling waivers a claim can lower your rank for later claims. Its API does not "
    "say which kind of order a league uses.\n"
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players.\n"
    "Trending adds: Sleeper.\n"
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess."
)

STARTER, SCRUB = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
LINEUP = team_lineup([("QB", player("Passer", "QB", 27.0)), ("WR", STARTER)], [SCRUB])
SECOND, SPARE = player("Second", "WR", 7.0), player("Spare", "WR", 1.5)
# Two receiver slots, so that two moves can both add points.
TWO_RECEIVERS = team_lineup(
    [("QB", player("Passer", "QB", 27.0)), ("WR", STARTER), ("WR", SECOND)], [SCRUB, SPARE]
)


def advise(  # noqa: PLR0913 - the options are find_targets', named
    *free: tuple[str, float | None],
    open_spots: int = 0,
    reserve_spots: Sequence[Spot] = (),
    trending: dict[str, int] | None = None,
    budget_left: int | None = None,
    rival_budget: int | None = None,
    last_run: bool = False,
    later: dict[str, float] | None = None,
    lineup: TeamLineup = LINEUP,
) -> WaiverAdvice:
    """The advice for `lineup`, a team with one receiver slot unless another is given, with
    free-agent receivers named."""
    outlooks = [player("Passer", "QB", 27.0), STARTER, SCRUB, SECOND, SPARE]
    outlooks += [player(name, "WR", points, team="MIA") for name, points in free]
    return find_targets(
        lineup,
        [name for name, _ in free],
        [WeekOutlooks(15, {item.player_id: item for item in outlooks})],
        BEFORE,
        open_spots=open_spots,
        reserve_spots=reserve_spots,
        trending=trending,
        budget_left=budget_left,
        rival_budget=rival_budget,
        last_run=last_run,
        later=later,
    )


def report(advice: WaiverAdvice | None, league: League = LEAGUE) -> WaiverReport:
    entry = LeagueLineup(league, LINEUP if advice else None)
    return WaiverReport(2026, 15, [TeamWaivers(entry, advice)])


def test_the_notes_say_what_the_source_of_the_projections_is_slow_to_notice() -> None:
    dataset = standard_dataset()

    baseline = footnotes_for(Baseline(dataset), COMMANDS)
    model = footnotes_for(UsageModel(dataset), COMMANDS)

    assert baseline == FOOTNOTES
    # The same notes in the same order, with the model's note on a change of role.
    assert model == tuple(MODEL_ROLE_NOTE if note == ROLE_NOTE else note for note in FOOTNOTES)
    assert ROLE_NOTE in FOOTNOTES
    assert ROLE_NOTE not in model


def test_the_page_names_the_backtest_page_where_the_command_line_names_the_command() -> None:
    dataset = standard_dataset()
    shown = footnotes_for(UsageModel(dataset), WEB_APP)
    printed = footnotes_for(UsageModel(dataset), COMMANDS)
    backtest = checks(WEB_APP)

    assert backtest == (
        "These figures are estimates. The Backtest page checks the projections behind them "
        "against past seasons, but not the waiver percentages or the bids."
    )
    # Every other note is the command line's.
    assert shown == tuple(backtest if note == CHECKS else note for note in printed)


def test_the_text_report_prints_the_notes_it_was_given() -> None:
    notes = footnotes_for(UsageModel(standard_dataset()), COMMANDS)
    entry = LeagueLineup(LEAGUE, None)

    text = render_text(WaiverReport(2026, 15, [TeamWaivers(entry, None)], notes))

    assert MODEL_ROLE_NOTE in text
    assert ROLE_NOTE not in text


def test_the_weeks_a_report_covers() -> None:
    assert weeks_label([15]) == "week 15"
    assert weeks_label([15, 17]) == "weeks 15 to 17"
    # A week between them that counts nothing is left out by name, and one before them need not be.
    between, before = weeks_label([14, 16, 17], [15]), weeks_label([16, 17], [14, 15])
    assert (between, before) == ("weeks 14, 16 and 17", "weeks 16 to 17")


def test_a_move_is_described_with_its_drop() -> None:
    with_drop = advise(("Wire", 15.0)).targets[0]
    without = advise(("Wire", 15.0), open_spots=1).targets[0]

    assert describe_move(with_drop) == "Add Wire (WR, MIA), drop Scrub (WR, KC)"
    assert describe_move(without) == "Add Wire (WR, MIA)"
    assert verdict(with_drop) == "+7.0 points, 84% to add points"


def borrowing(count: int = 1) -> WaiverAdvice:
    """The advice where `count` injured players have to move to reserve to make the room."""
    hurt = [player(name, "RB", None, injury_status="IR") for name in ("Hurt", "Sore", "Lame")]
    moved = team_lineup([], hurt[:count]).bench
    return advise(("Wire", 15.0), reserve_spots=[moved], budget_left=63)


def test_a_move_is_described_with_who_goes_to_reserve_first() -> None:
    described = [describe_move(borrowing(count).targets[0]) for count in (1, 2, 3)]

    assert described == [
        "Add Wire (WR, MIA), move Hurt (RB, KC) [IR] to reserve first",
        "Add Wire (WR, MIA), move Hurt (RB, KC) [IR] and Sore (RB, KC) [IR] to reserve first",
        (
            "Add Wire (WR, MIA), move Hurt (RB, KC) [IR], Sore (RB, KC) [IR] and "
            "Lame (RB, KC) [IR] to reserve first"
        ),
    ]


def test_a_move_in_a_dynasty_league_gives_what_it_adds_after_this_season() -> None:
    target = advise(("Wire", 15.0), later={"Wire": 12.5}).targets[0]

    assert verdict(target) == "+7.0 points, 84% to add points; +12.5 after this season"


def test_a_bid_is_described_against_the_budget_left() -> None:
    target = advise(("Wire", 15.0), budget_left=63).targets[0]
    spent = advise(("Wire", 15.0), budget_left=0).targets[0]
    no_budget = advise(("Wire", 15.0)).targets[0]

    assert describe_bid(target, 63) == "Suggested bid: $32 of the $63 you have left."
    assert describe_bid(spent, 0) == "Suggested bid: $0, because your budget is spent."
    assert describe_bid(no_budget, None) is None


def test_a_bid_below_another_is_described_against_the_whole_budget() -> None:
    def bids(budget_left: int, *, last_run: bool = False) -> list[str | None]:
        advice = advise(
            ("Wire", 15.0),
            ("Tom", 12.0),
            budget_left=budget_left,
            last_run=last_run,
            lineup=TWO_RECEIVERS,
        )
        assert [target.made for target in advice.targets] == [0, 1]
        return [describe_bid(target, budget_left) for target in advice.targets]

    # Not every claim wins, so the second move bids from the whole $63 as the first does,
    # and its sentence says nothing of the bid above it.
    assert bids(63) == [
        "Suggested bid: $32 of the $63 you have left.",
        "Suggested bid: $25 of the $63 you have left.",
    ]
    # Together they can come to more than the budget: $60 and $25 of $63.
    assert bids(63, last_run=True) == [
        f"Suggested bid: $60 of the $63 you have left. {LAST_WEEK_BID}",
        "Suggested bid: $25 of the $63 you have left.",
    ]
    # A budget spent before this week says so on every move.
    assert bids(0) == ["Suggested bid: $0, because your budget is spent."] * 2


def test_a_bid_says_when_no_other_team_can_match_it() -> None:
    capped = advise(("Wire", 15.0), budget_left=63, rival_budget=6).targets[0]
    broke = advise(("Wire", 15.0), budget_left=63, rival_budget=0).targets[0]
    richer = advise(("Wire", 15.0), budget_left=63, rival_budget=40).targets[0]
    spent = advise(("Wire", 15.0), budget_left=0, rival_budget=6).targets[0]

    assert describe_bid(capped, 63) == (
        "Suggested bid: $7 of the $63 you have left. No other team with players and a manager "
        "has more than $6 left."
    )
    assert describe_bid(broke, 63) == (
        "Suggested bid: $1 of the $63 you have left. No other team with players and a manager "
        "has any budget left."
    )
    # Another team could match the bid, so what it has left goes unsaid.
    assert describe_bid(richer, 63) == "Suggested bid: $32 of the $63 you have left."
    assert describe_bid(spent, 0) == "Suggested bid: $0, because your budget is spent."


def test_a_bid_in_the_league_s_last_week_says_why_it_is_over_half() -> None:
    whole = advise(("Wire", 15.0), budget_left=63, last_run=True).targets[0]
    capped = advise(("Wire", 15.0), budget_left=63, rival_budget=40, last_run=True).targets[0]
    small = advise(("Wire", 15.0), budget_left=63, rival_budget=6, last_run=True).targets[0]

    assert describe_bid(whole, 63) == (
        "Suggested bid: $63 of the $63 you have left. No week of the league's season is left "
        "after this one, and the waiver budget is taken to start again each season, so the bid "
        "is not held to half of what you have left."
    )
    assert describe_bid(capped, 63) == (
        f"Suggested bid: $41 of the $63 you have left. {LAST_WEEK_BID} No other team with "
        "players and a manager has more than $40 left."
    )
    # A bid within half of the budget left needs no word on the last week.
    assert describe_bid(small, 63) == (
        "Suggested bid: $7 of the $63 you have left. No other team with players and a manager "
        "has more than $6 left."
    )
    section = html_section(LEAGUE, advise(("Wire", 15.0), budget_left=63, last_run=True))
    assert f"<li>{html_prose(describe_bid(whole, 63) or '')}</li>" in section
    assert "the league&#x27;s season" in section


def test_the_text_report_ranks_the_targets_and_lists_the_trending_players() -> None:
    advice = advise(
        ("Wire", 15.0),
        ("Depth", 6.0),
        ("Unknown", None),
        budget_left=63,
        trending={"Wire": 2600, "Depth": 900, "Unknown": 700},
    )

    assert render_text(report(advice)) == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Waiver targets for week 15\n"
        "    1. Add Wire (WR, MIA), drop Scrub (WR, KC): +7.0 points, 84% to add points\n"
        "         - Suggested bid: $32 of the $63 you have left.\n"
        "         - Week 15: starts at WR for a projected 15.0 points, and Starter leaves "
        "your lineup (+7.0).\n"
        "         - Dropping Scrub costs your lineup nothing in these weeks.\n"
        "         - Trending on Sleeper: added 2,600 times in the last 24 hours.\n"
        "  Most added on Sleeper and free in this league\n"
        "    Depth (WR, MIA): 900 adds in the last 24 hours. The projections do not rate him "
        "among the best pickups for your team.\n"
        "    Unknown (WR, MIA): 700 adds in the last 24 hours. He has no projection.\n"
        "\n"
        f"{FOOTER}"
    )


def test_the_text_report_says_when_there_is_no_move() -> None:
    assert render_text(report(advise(("Depth", 6.0)))) == (
        f"Synthetic League (2026), week 15: Synthetic Squad\n  {NO_MOVE}\n\n{FOOTER}"
    )
    assert NO_MOVE == "No move this week: nobody available clearly beats your bench."


def test_the_text_report_for_a_league_without_a_team() -> None:
    assert render_text(report(None)) == (
        f"Synthetic League (2026), week 15\n  You have no team in this league.\n\n{FOOTER}"
    )


def test_a_keeper_league_s_targets_carry_a_warning() -> None:
    with_targets = render_text(report(advise(("Wire", 15.0)), DYNASTY))
    without = render_text(report(advise(("Depth", 6.0)), DYNASTY))
    redraft = render_text(report(advise(("Wire", 15.0))))

    assert f"  {KEEPER_NOTE}\n" in with_targets
    assert KEEPER_NOTE not in without
    assert KEEPER_NOTE not in redraft


def test_the_html_section_shows_each_target_as_a_card() -> None:
    advice = advise(
        ("Wire", 15.0),
        ("Tom & Jerry", 12.0),
        ("Depth", 6.0),
        budget_left=63,
        trending={"Wire": 2600, "Depth": 900},
        lineup=TWO_RECEIVERS,
    )

    section = html_section(LEAGUE, advice)

    assert section.startswith("<h3>Waiver targets for week 15</h3>\n")
    assert '<span class="slot">Add 1</span><span class="name">Wire ' in section
    assert '<span class="figures">+8.0 points, 87% to add points</span>' in section
    assert f'<p class="soft">{INTRO}</p>' in section
    assert "<li>Drop Scrub (WR, KC).</li>" in section
    assert "<li>Suggested bid: $32 of the $63 you have left.</li>" in section
    # Names are escaped, and a target who is not trending carries no tag. The second move is
    # counted with the first made, and bids from the whole budget, as the first does.
    assert '<span class="slot">Add 2</span><span class="name">Tom &amp; Jerry ' in section
    assert "<li>Drop Spare (WR, KC).</li>" in section
    assert "<li>Suggested bid: $25 of the $63 you have left.</li>" in section
    assert "<li>Counted with move 1 made first.</li>" in section
    assert section.count('<span class="tag new">Trending</span>') == 1
    assert "<h3>Most added on Sleeper and free in this league</h3>" in section
    assert '<span class="slot">Trending</span><span class="name">Depth ' in section
    assert "<li>900 adds in the last 24 hours. The projections do not rate him" in section
    assert KEEPER_NOTE not in section


def test_the_html_section_escapes_a_near_certain_chance() -> None:
    section = html_section(LEAGUE, advise(("Wire", 60.0)))

    assert "+52.0 points, &gt;99% to add points" in section


def test_the_html_section_without_a_drop_or_a_budget() -> None:
    section = html_section(LEAGUE, advise(("Wire", 15.0), open_spots=1))

    assert "<li>Drop " not in section
    assert "Suggested bid" not in section
    assert "<li>You have an open roster spot, so nobody has to be dropped.</li>" in section
    assert "Most added on Sleeper" not in section


def listed(status: str | None, *names: str) -> tuple[LineupPlayer, ...]:
    players = [player(name, "RB", None, injury_status=status) for name in names]
    return team_lineup([], players).bench


def test_the_line_on_a_locked_roster_names_who_is_on_reserve() -> None:
    lines = [roster_locked(listed(None, *names)) for names in (("Kept",), ("Kept", "Hurt", "Sore"))]

    assert lines == [
        (
            "Kept is on reserve and no longer qualifies for it, so Sleeper locks your roster: "
            "nobody can be added or claimed until he comes off it."
        ),
        (
            "Kept, Hurt and Sore are on reserve and no longer qualify for it, so Sleeper locks "
            "your roster: nobody can be added or claimed until they come off it."
        ),
    ]


def test_the_line_on_a_roster_that_will_lock_names_who_is_or_goes_there_and_when() -> None:
    """The Wednesday is Sleeper's for a player listed Out alone. In a league that lets a Doubtful
    player there and not one listed Out, being ruled out again does not let him stay."""
    kept, both = listed("Out", "Kept"), listed("Out", "Kept", "Hurt")
    doubtful = listed("Doubtful", "Sore")

    lines = [
        roster_will_lock(kept),
        roster_will_lock(both),
        roster_will_lock(doubtful),
        roster_will_lock(kept, doubtful, played=True),
        roster_will_lock((), both, played=True),
    ]

    week = "by an injury tag for one week, which should go"
    late = ", about when a claim for a pickup who has already played can first run"
    his, their = (
        f"Unless a new tag lets {whom} stay there, Sleeper then locks your roster: nobody can be "
        f"added or claimed until {until} off reserve."
        for whom, until in (("him", "he comes"), ("them", "they come"))
    )
    assert lines == [
        f"Kept is on reserve {week} early on the Wednesday after it. {his}",
        f"Kept and Hurt are on reserve {week} early on the Wednesday after it. {their}",
        f"Sore is on reserve {week} soon after it. {his}",
        (
            "Kept is on reserve and Sore goes to reserve in the moves below "
            f"{week} soon after it{late}. {their}"
        ),
        (
            f"Kept and Hurt go to reserve in the moves below {week} early on the Wednesday after "
            f"it{late}. {their}"
        ),
    ]


def test_a_roster_that_locks_is_said_above_the_moves_and_where_there_are_none() -> None:
    line = roster_locked(listed(None, "Kept"))
    some = replace(borrowing(), lock=line)
    none = replace(some, targets=())

    text, without = (render_text(report(advice)).split("\n") for advice in (some, none))
    section, empty = (html_section(LEAGUE, advice).split("\n") for advice in (some, none))

    above, alone = f"{line} {ROOM_NOT_COUNTED}", f"{line} {NO_MOVE_LOCKED}"
    shown = [html_prose(f"{above} {INTRO}"), html_prose(alone)]
    assert text[1:3] == [f"  {above}", "  Waiver targets for week 15"]
    # Somebody may beat the bench who would only need a reserve spot, which no move uses then.
    assert without[1] == f"  {alone}"
    assert [section[1], empty[1]] == [f'<p class="soft">{shown[0]}</p>', f"<p>{shown[1]}</p>"]
    assert NO_MOVE_LOCKED == (
        "No move this week: with your roster as it is, nobody available clearly beats your bench."
    )


def test_the_html_section_says_first_who_goes_to_reserve() -> None:
    advice = borrowing()

    section = html_section(LEAGUE, advice)
    text = render_text(report(advice))

    assert "<li>Drop " not in section
    moved = "Move Hurt (RB, KC) [IR] to reserve first."
    assert f'<ul class="reasons"><li>{moved}</li><li>Suggested bid: $' in section
    # The command line has it beside the pickup's name, and not again below.
    assert moved not in text


def test_the_html_section_says_when_there_is_no_move() -> None:
    section = html_section(DYNASTY, advise(("Depth", 6.0)))

    assert section == f"<h3>Waiver targets for week 15</h3>\n<p>{NO_MOVE}</p>"


def test_the_weeks_that_count_nothing_for_a_team_are_named_above_its_moves() -> None:
    lines = [idle_line(idle) for idle in ((), (15,), (15, 16), (14, 15, 16))]
    advice = replace(advise(("Wire", 15.0)), idle=(14,))
    line = idle_line(advice.idle) or ""
    above = intro(advice)
    text = render_text(report(advice))
    none = no_move(replace(advise(("Depth", 6.0)), idle=(14,)))

    after = "of the league's playoffs, so a move's points then are not counted."
    assert lines == [
        None,
        f"Your team has no game in week 15 {after}",
        f"Your team has no game in weeks 15 and 16 {after}",
        f"Your team has no game in weeks 14, 15 and 16 {after}",
    ]
    assert above == f"{line} {INTRO}"
    assert f"  {line}\n  Waiver targets for week 15\n" in text
    named = heading(replace(advice, weeks=(14, 16, 17), idle=(15,)))
    assert named == "Waiver targets for weeks 14, 16 and 17"
    assert none == f"{line} {NO_MOVE}"


def test_the_weeks_that_count_nothing_come_before_a_roster_that_locks() -> None:
    lock = roster_locked(listed(None, "Kept"))
    advice = replace(borrowing(), idle=(14,), lock=lock)

    above, alone = intro(advice), no_move(replace(advice, targets=()))

    line = idle_line(advice.idle)
    assert above == f"{line} {lock} {ROOM_NOT_COUNTED} {INTRO}"
    assert alone == f"{line} {lock} {NO_MOVE_LOCKED}"


def test_a_team_with_nothing_left_to_play_for_is_told_why_no_move_is_suggested() -> None:
    lines = [no_moves(out) for out in (Out.PLAYOFFS, Out.PLACES)]

    assert lines == [
        (
            "Your team can no longer make the playoffs, so what a move adds this season is not "
            "counted, and none is suggested."
        ),
        (
            "Your team can no longer play for first, second or third place, so what a move adds "
            "this season is not counted, and none is suggested."
        ),
    ]


def test_a_dynasty_league_s_targets_say_they_count_the_seasons_after() -> None:
    counted = render_text(report(advise(("Wire", 15.0), later={}), DYNASTY))
    section = html_section(DYNASTY, advise(("Wire", 15.0), later={}))

    assert f"  {DYNASTY_NOTE}\n" in counted
    assert KEEPER_NOTE not in counted
    assert f'<p class="soft">{html_prose(DYNASTY_NOTE)}</p>' in section
    assert f'<p class="soft">{DYNASTY_INTRO}</p>' in section


def test_a_stash_shows_its_verdict_on_the_page() -> None:
    section = html_section(DYNASTY, advise(("Young", 3.0), later={"Young": 80.0, "Scrub": 2.0}))

    figures = "stash for later seasons, +78.0 after this season and +0.0 points in it"
    assert f'<span class="figures">{figures}</span>' in section


def test_the_dynasty_note_gives_the_cap_on_the_seasons_counted() -> None:
    assert dynasty_note(None) == DYNASTY_NOTE
    assert (
        dynasty_note(1) == f"{DYNASTY_NOTE} The later values count up to 1 season after this one."
    )
    assert dynasty_note(3).endswith("The later values count up to 3 seasons after this one.")
    capped = advise(("Wire", 15.0), later={})
    assert render_text(report(replace(capped, later_cap=2), DYNASTY)).count(dynasty_note(2)) == 1


def test_the_html_section_warns_about_a_keeper_league() -> None:
    section = html_section(DYNASTY, advise(("Wire", 15.0)))

    assert f'<p class="soft">{KEEPER_NOTE}</p>' in section


def test_a_stash_says_it_is_for_the_seasons_after_this_one() -> None:
    target = advise(("Young", 3.0), later={"Young": 90.0}).targets[0]

    assert target.stash
    assert (
        verdict(target) == "stash for later seasons, +90.0 after this season and +0.0 points in it"
    )


def test_a_bid_says_how_it_compares_with_the_league_s_contested_claims() -> None:
    target = advise(("Wire", 15.0), budget_left=63).targets[0]
    past = PastClaims("WR", claims=9, contested=5, bids=(5, 10, 31, 32, 40))

    # $32 beats three of the winning bids. The one it equals does not count, since how a tie
    # was settled is not known.
    assert describe_bid(replace(target, past=past), 63) == (
        "Suggested bid: $32 of the $63 you have left. Of the 5 WR claims this season that "
        "another team also bid on, $32 would have beaten the winning bid in 3. The dearest "
        "went for $40."
    )
    every = replace(past, position=None)
    assert describe_bid(replace(target, past=every), 63) == (
        "Suggested bid: $32 of the $63 you have left. Of the 5 claims at any position this "
        "season that another team also bid on, $32 would have beaten the winning bid in 3. "
        "The dearest went for $40."
    )
    # A spent budget has no bid to compare.
    spent = advise(("Wire", 15.0), budget_left=0).targets[0]
    assert describe_bid(replace(spent, past=past), 0) == (
        "Suggested bid: $0, because your budget is spent."
    )


@pytest.mark.parametrize(
    ("position", "ordinal"),
    [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th"), (21, "21st")],
)
def test_a_league_without_a_budget_says_where_you_stand_in_the_waiver_order(
    position: int, ordinal: str
) -> None:
    target = advise(("Wire", 15.0)).targets[0]
    past = PastClaims("WR", claims=14, contested=2)

    assert describe_bid(replace(target, priority=Priority(position, 24)), None) == (
        f"Your waiver priority is {ordinal} of 24."
    )
    assert describe_bid(replace(target, priority=Priority(position, 24), past=past), None) == (
        f"Your waiver priority is {ordinal} of 24. Of the 14 WR claims this season, 2 had "
        "another team claiming the same player."
    )
    assert describe_bid(replace(target, past=past), None) == (
        "Of the 14 WR claims this season, 2 had another team claiming the same player."
    )


def test_the_weeks_after_the_next_cut_are_named_with_the_chance_to_still_be_in() -> None:
    weights = {10: 1.0, 11: 0.81, 12: 0.63, 13: 0.4, 14: 0.2}

    assert still_in_line(weights, (10, 11)) == (
        "This league cuts the lowest score each week, so each week after week 10 counts at "
        "the chance your team is still in then: 81% in week 11."
    )
    assert chances_in_weeks([(11, 0.81), (12, 0.63)]) == "81% in week 11 and 63% in week 12"
    assert chances_in_weeks([(11, 0.81), (12, 0.63), (13, 0.4)]) == (
        "81% in week 11, 63% in week 12 and 40% in week 13"
    )
    assert chances_in_weeks([(11, 0.81), (12, 0.63), (13, 0.4), (14, 0.2)]) == (
        "from 81% in week 11 to 20% in week 14"
    )
    line = still_in_line(weights, (10, 11, 12, 13, 14))
    assert line is not None
    assert line.endswith("then: from 81% in week 11 to 20% in week 14.")


def test_a_chance_that_reads_alike_in_every_week_is_given_once() -> None:
    assert chances_in_weeks([(16, 0.071), (17, 0.068)]) == "7% in weeks 16 and 17"
    assert chances_in_weeks([(15, 0.07), (16, 0.07), (17, 0.07)]) == "7% in weeks 15 to 17"
    assert chance_range([(16, 0.07)]) == "7% in week 16"
    assert chance_range([(16, 0.07)], weeks=False) == "7%"
    assert chance_range([(16, 0.98), (17, 0.62)], weeks=False) == "from 98% to 62%"
    assert chance_range([(16, 0.98), (17, 0.981)], weeks=False) == "98%"


def test_a_week_no_team_left_plays_reads_as_settled() -> None:
    """As after a week with two cuts, where the horizon has a week after the runs have the
    last two play: no team is in then, as the playoffs page would give it."""
    assert chances_in_weeks([(16, 0.07), (17, 0.0)]) == "7% in week 16 and 0% in week 17"
    assert chance_range([(16, 0.07), (17, 0.0)], weeks=False) == "from 7% to 0%"
    assert chance_range([(16, 0.001), (17, 0.0)]) == "from <1% in week 16 to 0% in week 17"
    assert chance_range([(16, 1.0), (17, 0.999)]) == "from 100% in week 16 to >99% in week 17"


def test_no_line_on_the_chance_to_still_be_in_without_a_week_after_the_next_cut() -> None:
    assert still_in_line(None, (15, 16)) is None
    assert still_in_line({}, (15, 16)) is None
    assert still_in_line({15: 1.0, 16: 0.5}, (15,)) is None
    # A week before the next cut's counts in full and is not one after it.
    assert still_in_line({15: 1.0, 16: 0.5}, (14, 15)) is None


@pytest.mark.parametrize(
    ("weights", "weeks", "later"),
    [
        # Week 16 counts at the chance to survive week 15's cut alone.
        ({15: 1.0, 16: 0.5}, (15, 16), False),
        # Week 17's chance turns on week 16's cut too.
        ({15: 1.0, 16: 0.5, 17: 0.2}, (15, 16, 17), True),
        # Unless the command does not count week 17.
        ({15: 1.0, 16: 0.5, 17: 0.2}, (15, 16), False),
        # A week after the league is over counts nothing, whatever cut comes before it.
        ({15: 1.0, 16: 0.5, 17: 0.0}, (15, 16, 17), False),
        (None, (15, 16, 17), False),
    ],
)
def test_a_week_turns_on_a_later_cut_from_two_weeks_after_the_next_one(
    weights: dict[int, float] | None, weeks: tuple[int, ...], later: bool
) -> None:
    assert rests_on_later_cuts(weights, weeks) is later


def test_a_league_that_cuts_a_team_each_week_says_how_its_later_weeks_count() -> None:
    advice = replace(advise(("Wire", 15.0)), weeks=(15, 16), weights={15: 1.0, 16: 0.5})
    line = still_in_line(advice.weights, advice.weeks)

    assert line is not None
    assert league_note(LEAGUE, advice) == line
    assert f"  {line}\n" in render_text(report(advice))
    assert f'<p class="soft">{html_prose(line)}</p>' in html_section(LEAGUE, advice)
    no_move = replace(advise(("Depth", 6.0)), weeks=(15, 16), weights={15: 1.0, 16: 0.5})
    assert line not in render_text(report(no_move))
