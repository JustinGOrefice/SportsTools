"""Rookie picks in `values` and `trade`, against the fake Sleeper and synthetic statistics.
Nothing here is real league data."""

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Dataset
from sportstools.projections.sources import BASELINE
from sportstools.values.pick_report import PICKS_NOTE, PICKS_TITLE, TABLE_NOTES, TRADE_NOTES
from sportstools.values.picks import NO_ROUNDS, capped
from sportstools.values.report import DRAFTED_NOTE
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    LEAGUES_2026,
    POSTSEASON,
    PRESEASON,
    RENEWED_ID,
    WEEK_17,
    WEEK_18,
    dynasty_sleeper,
    pick_json,
    renew,
    season_dataset,
    trade_picks,
    with_2027,
)

DYNASTY = ("--league", "Everlasting")
IN_SEASON = datetime(2026, 12, 24, 12, tzinfo=UTC)
AFTER_SEASON = datetime(2027, 1, 14, 12, tzinfo=UTC)

# A pick of a draft already held, and three of drafts to come: the owner has the rival's 2027
# first, and the rival the owner's 2027 second and the third team's 2028 first.
MOVES = (
    pick_json(2026, 1, 1, 2),
    pick_json(2027, 1, 2, 1, before=2),
    pick_json(2027, 2, 1, 2),
    pick_json(2028, 1, 3, 2, before=3),
)
# What a pick of each round is worth in a league of three teams, and the least and the most.
FIRST_ROUND = "  +110.8    +80.3   +152.4"
SECOND_ROUND = "   +65.9    +61.0    +71.3"
THEIR_PICKS = (
    "Rival Manager's picks: 2027 2nd; 2027 2nd from Synthetic Squad; 2028 1st; 2028 1st from "
    "Team 3; 2028 2nd; 2029 1st; 2029 2nd."
)
YOUR_PICKS = (
    "Your picks: 2027 1st; 2027 1st from Rival Manager; 2028 1st; 2028 2nd; 2029 1st; 2029 2nd."
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


class Run:
    """Runs a command as it is typed, in week 17 unless it is told another day."""

    def __init__(
        self,
        settings: Settings,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self.settings, self.capsys, self.monkeypatch = settings, capsys, monkeypatch
        self.now = IN_SEASON
        self.data = season_dataset(16)

    def after_the_season(self) -> None:
        self.now, self.data = AFTER_SEASON, season_dataset()

    def __call__(self, fake: FakeSleeper, *argv: str, data: Dataset | None = None) -> str:
        """What a command that worked printed."""
        code, out, err = self.ended(fake, *argv, data=data)
        assert (code, err) == (0, "")
        return out

    def error(self, fake: FakeSleeper, *argv: str) -> str:
        """What a command that did not said."""
        code, out, err = self.ended(fake, *argv)
        assert (code, out) == (1, "")
        return err.removeprefix("error: ").removesuffix("\n")

    def ended(
        self, fake: FakeSleeper, *argv: str, data: Dataset | None = None
    ) -> tuple[int, str, str]:
        self.monkeypatch.setattr(cli, "current_time", lambda: self.now)
        code = main(argv, settings=self.settings, client=fake.client(), dataset=data or self.data)
        found = self.capsys.readouterr()
        return code, found.out, found.err


@pytest.fixture
def run(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Run:
    return Run(settings, capsys, monkeypatch)


def everlasting(
    calendar: Mapping[str, Any] = WEEK_17, *moves: Mapping[str, Any], rounds: int = 2
) -> FakeSleeper:
    fake = dynasty_sleeper(calendar)
    trade_picks(fake, *(moves or MOVES), rounds=rounds)
    return fake


def your_picks(out: str) -> list[str]:
    """The owner's rookie picks as `values` lists them, without the title and the indent."""
    section = out.partition(f"      {PICKS_TITLE}")[2].partition("\n\n")[0]
    return [line.strip() for line in section.splitlines()[1:]]


YOURS = [
    f"2027 1st                                 {FIRST_ROUND}",
    f"2027 1st from Rival Manager              {FIRST_ROUND}",
    f"2028 1st                                 {FIRST_ROUND}",
    f"2028 2nd                                 {SECOND_ROUND}",
    f"2029 1st                                 {FIRST_ROUND}",
    f"2029 2nd                                 {SECOND_ROUND}",
    "Your 6 picks are worth +574.9 in all.",
]


def test_values_lists_your_picks_after_your_players(run: Run) -> None:
    """In season: the 2026 draft is over, whose picks Sleeper goes on listing."""
    out = run(everlasting(), "values", *DYNASTY)

    assert your_picks(out) == YOURS
    title = "      Your rookie picks                           Later   Lowest  Highest\n"
    assert out.index("      Not valued: 1 ") < out.index(title) < out.index("most valuable in the")
    for note in TABLE_NOTES:
        assert note in out


def test_the_picks_change_nothing_of_the_players_values(run: Run) -> None:
    """The figures, and who is worth most, are those of a league whose picks are not known."""
    fake = everlasting()
    unknown = everlasting()
    unknown.routes[LEAGUES_2026][0]["settings"]["draft_rounds"] = None

    with_picks, without = (run(each, "values", *DYNASTY) for each in (fake, unknown))

    def players(out: str) -> list[str]:
        yours, _, rest = out.partition(f"      {PICKS_TITLE}")
        return [yours, rest.split("\n\n")[1]]

    assert players(with_picks) == players(without)
    assert your_picks(without) == [NO_ROUNDS]
    assert PICKS_NOTE not in without


def test_after_the_season_the_same_picks_are_worth_the_same(run: Run) -> None:
    run.after_the_season()

    out = run(everlasting(POSTSEASON), "values", *DYNASTY)

    assert "  Values for the seasons from 2027 on, with 3 teams." in out
    assert your_picks(out) == YOURS


def test_a_renewed_league_counts_its_own_draft_until_it_is_held(run: Run) -> None:
    """The draft's order is set: the owner drafts last in it, and the rival first."""
    fake = everlasting(PRESEASON)
    renew(fake)
    draft = {
        "draft_id": "7",
        "season": "2027",
        "type": "snake",
        "status": "pre_draft",
        "settings": {"rounds": 2, "teams": 3},
        "draft_order": {"a user": 1},
    }
    fake.routes[f"/league/{RENEWED_ID}/drafts"] = [draft]
    fake.routes["/draft/7"] = draft | {"slot_to_roster_id": {"1": 2, "2": 3, "3": 1}}
    run.now = datetime(2027, 8, 20, 12, tzinfo=UTC)
    data = with_2027(season_dataset())

    before = run(fake, "values", *DYNASTY, data=data)
    draft["status"] = "complete"
    run.settings = Settings(
        sleeper_username="test_manager",
        cache_dir=run.settings.cache_dir / "later",
        projection_source=BASELINE,
    )
    after = run(fake, "values", *DYNASTY, data=data)

    assert [line.split("  ")[0] for line in your_picks(before)[:3]] == [
        "2027 1.03",
        "2027 1.01 from Rival Manager",
        "2028 1st",
    ]
    assert your_picks(before)[1].split()[-3:] == ["+152.4", "-", "-"]
    assert [line.split("  ")[0] for line in your_picks(after)[:2]] == ["2028 1st", "2028 2nd"]


def test_only_a_dynasty_league_has_picks(run: Run) -> None:
    fake = everlasting()

    out = run(fake, "values", "--league", "One Year")

    assert PICKS_TITLE not in out
    assert not [path for path in fake.requests if "traded_picks" in path or "drafts" in path]


@pytest.mark.parametrize("over", [False, True], ids=["in season", "its season over"])
def test_the_waiver_wire_reads_no_picks(run: Run, over: bool) -> None:
    """Nor does it once the league's playoffs have ended, when it suggests no move."""
    fake = everlasting(WEEK_18 if over else WEEK_17)
    if over:
        run.now, run.data = datetime(2027, 1, 7, 12, tzinfo=UTC), season_dataset(17)

    out = run(fake, "waivers", *DYNASTY)

    assert ("No move is suggested: Sleeper does not carry a move" in out) == over
    assert "rookie pick" not in out.casefold()
    assert not [path for path in fake.requests if "traded_picks" in path]


def test_a_cap_on_the_seasons_leaves_picks_without_a_value(run: Run) -> None:
    fake = everlasting()

    values = run(fake, "values", *DYNASTY, "--seasons", "2")
    refused = run.error(
        fake, "trade", *DYNASTY, "--seasons", "2", "--give", "2027 1st", "--get", "Wire"
    )

    assert your_picks(values) == [capped(2)]
    assert refused == capped(2)
    assert not [path for path in fake.requests if "traded_picks" in path]


def trade(give: str | list[str], get: str | list[str]) -> list[str]:
    sides = (("--give", give), ("--get", get))
    named = [
        (flag, name)
        for flag, names in sides
        for name in ([names] if isinstance(names, str) else names)
    ]
    return ["trade", *DYNASTY, *(part for pair in named for part in pair)]


def test_a_player_and_a_pick_for_a_better_player(run: Run) -> None:
    out = run(everlasting(), *trade(["Last Man", "2027 1st from Rival"], "Wire"))

    lines = out.splitlines()
    assert lines[1:5] == [
        "  A trade with Rival Manager, counted over week 17.",
        "  You give Last Man (WR, DAL) and the 2027 1st from Rival Manager.",
        "  You get Wire Wonder (WR, DET).",
        "  Worth making: it clearly adds points to your lineups.",
    ]
    assert lines[6] == "  For you: +8.8 points, >99% to add points; +741.8 after this season."
    assert "  Value above a replacement player                    Value    Later    Total\n" in out
    assert "    Give   2027 1st from Rival Manager                    -   +110.8   +110.8\n" in out
    assert "    In all you give +304.5 and get +1061.4, a difference of +756.9.\n" in out
    for note in TRADE_NOTES:
        assert note in out


def test_a_pick_alone_for_a_pick_alone(run: Run) -> None:
    out = run(everlasting(), *trade("2028 2nd", "2028 1st from Team 3"))

    assert out.splitlines()[1:8] == [
        "  A trade with Rival Manager, counted over week 17.",
        "  You give the 2028 2nd.",
        "  You get the 2028 1st from Team 3.",
        (
            "  Too close to call: it changes none of your best lineups, and adds or costs less "
            "than 60 points after this season."
        ),
        "",
        "  For you: +0.0 points, 50% to add points; +44.8 after this season.",
        "    - Week 17: no change to your lineup.",
    ]


def test_a_pick_trade_past_the_margin_is_worth_making(run: Run) -> None:
    """The first pick of the round, where an average one is too close to call."""
    out = run(everlasting(), *trade("2028 2nd", "2028 1.01 from Team 3"))

    assert out.splitlines()[3:7] == [
        "  You get the 2028 1st from Team 3 (as 1.01).",
        (
            "  Worth making for the seasons after this one: it adds at least 60 points this "
            "season and after it together."
        ),
        "",
        "  For you: +0.0 points, 50% to add points; +86.5 after this season.",
    ]


def test_after_the_season_a_player_goes_for_a_pick(run: Run) -> None:
    run.after_the_season()

    out = run(everlasting(POSTSEASON), *trade("Rush", "2027 1st"))

    # Of the other teams only the third has a 2027 first, which is its own.
    assert out.splitlines()[1:8] == [
        "  A trade with Team 3, counted over the seasons from 2027 on.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get the 2027 1st.",
        "  Not worth making: it costs at least 60 points over the seasons from 2027 on.",
        "",
        "  For you: -91.2 points.",
        (
            "    - The trade frees a roster spot, which the figures count as nothing: room for a "
            "rookie or a free agent."
        ),
    ]


def test_a_pick_to_get_with_no_player_needs_its_team_where_two_teams_have_the_round(
    run: Run,
) -> None:
    """The rival has your 2027 first and you theirs, and the third team keeps its own: the
    third team's is not taken for the one meant because it is a team's own."""
    swapped = everlasting(WEEK_17, MOVES[1], pick_json(2027, 1, 1, 2), *MOVES[2:])

    assert run.error(swapped, *trade("Rush", "2027 1st")) == (
        "'2027 1st' matches more than one pick on another team in Everlasting League: 2027 1st "
        "from Synthetic Squad; 2027 1st from Team 3. Give the team it began with too."
    )


def test_the_place_you_expect_counts_in_place_of_the_average(run: Run) -> None:
    out = run(everlasting(), *trade("2027 1.03 from Synthetic", "2027 2nd from Synth"))

    assert "  You give the 2027 1st (as 1.03).\n" in out
    # The last pick of the round is the least a first is worth, and the second an average.
    assert "    Give   2027 1st (as 1.03)                             -    +80.3    +80.3\n" in out
    assert "A round 1 pick counts" not in out
    # Every team has the same record and points, so the standings leave the whole round open.
    assert (
        "    The 2027 2nd from Synthetic Squad counts where Synthetic Squad's place in the "
        "standings may put it, from the 1st to the 3rd place in its round: from +61.0 to +71.3.\n"
    ) in out


def test_your_own_pick_is_taken_by_the_name_values_lists_it_by(run: Run) -> None:
    """The owner's own 2027 first is "2027 1st", though they have the rival's too."""
    out = run(everlasting(), *trade("2027 1st", "Wire"))

    assert "  You give the 2027 1st.\n" in out
    worth = FIRST_ROUND.split(maxsplit=1)[0]
    gives = f"    Give   2027 1st{' ' * 39}-{worth:>9}{worth:>9}\n"
    assert gives in out


def test_the_partner_s_own_pick_is_taken_by_the_name_its_picks_are_listed_by(run: Run) -> None:
    """The rival's own 2027 second is "2027 2nd", as `THEIR_PICKS` lists it, though the rival
    has yours too. The player to get says the pick is the rival's."""
    out = run(everlasting(), *trade("Rush", ["Wire", "2027 2nd"]))

    assert "  You get Wire Wonder (WR, DET) and the 2027 2nd.\n" in out
    worth = SECOND_ROUND.split(maxsplit=1)[0]
    gets = f"    Get    2027 2nd{' ' * 39}-{worth:>9}{worth:>9}\n"
    assert gets in out


# The Fantasy Football guide's "Naming a rookie pick" examples.
FANTASY_FOOTBALL_GUIDE_TRADES = (
    trade(["Rush Carrier", "2027 1st from Rival"], "Wire Wonder"),
    trade("2028 2nd", "2027 1st from Team 3"),
    trade("2027 1.03", "Wire Wonder"),
)


@pytest.mark.parametrize(
    ("moves", "trades"),
    [(MOVES, FANTASY_FOOTBALL_GUIDE_TRADES), (MOVES[2:], FANTASY_FOOTBALL_GUIDE_TRADES[1:])],
    ids=["the rival's first traded to you", "no first traded"],
)
def test_the_fantasy_football_guide_trades_of_picks_can_be_made(
    run: Run, moves: tuple[Mapping[str, Any], ...], trades: tuple[list[str], ...]
) -> None:
    """The first gives the rival's 2027 first, which you have only where it was traded."""
    fake = everlasting(WEEK_17, *moves)

    for argv in trades:
        run(fake, *argv)


@pytest.mark.parametrize(
    ("give", "get", "said"),
    [
        ("2027 2nd", "Wire", f"No pick of yours matches '2027 2nd'. {YOUR_PICKS}"),
        (
            "Rush",
            "2027 2nd",
            "'2027 2nd' matches more than one pick on another team in Everlasting League: 2027 "
            "2nd from Synthetic Squad; 2027 2nd from Rival Manager; 2027 2nd from Team 3. Give "
            "the team it began with too.",
        ),
        # The player to get says which team the pick comes from.
        (
            "Rush",
            ["Wire", "2027 1st from Team 3"],
            "No pick of Rival Manager's matches '2027 1st from Team 3'. Team 3 has the 2027 1st. "
            f"{THEIR_PICKS}",
        ),
        (
            "Rush",
            ["2027 2nd from Rival", "2027 1st from Team 3"],
            "A trade here is between two teams, and the players and picks to get are on 2: Rival "
            "Manager, Team 3.",
        ),
        (["2028 1st", "2028 round 1"], "Wire", "The 2028 1st is named more than once."),
        (
            "2027 first",
            "Wire",
            '\'2027 first\' is not a pick as a trade names one: "2027 1st", "2027 round 1" or '
            '"2027 1.03", with "from" and a team\'s name after it.',
        ),
        (
            "2027 1.04",
            "Wire",
            "'2027 1.04' is not a pick here: a round has 3 picks, one for each team.",
        ),
    ],
)
def test_a_pick_that_cannot_be_told_says_what_there_is(
    run: Run, give: str | list[str], get: str | list[str], said: str
) -> None:
    assert run.error(everlasting(), *trade(give, get)) == said


def test_the_player_to_get_tells_which_team_a_pick_comes_from(run: Run) -> None:
    out = run(everlasting(), *trade("Rush", ["Wire", "2028 1st from Rival"]))

    assert "  You get Wire Wonder (WR, DET) and the 2028 1st.\n" in out


@pytest.mark.parametrize("kind", [0, 1], ids=["redraft", "keeper"])
def test_a_pick_in_a_league_of_one_season_is_refused(run: Run, kind: int) -> None:
    fake = everlasting()
    fake.routes[LEAGUES_2026][0]["settings"]["type"] = kind

    refused = run.error(fake, *trade("2027 1st", "Wire"))
    values = run(fake, "values", *DYNASTY)

    assert refused == (
        "Rookie picks count only in a dynasty league, and Everlasting League is not one."
    )
    assert PICKS_TITLE not in values


def test_a_pick_is_refused_where_the_rounds_are_not_known(run: Run) -> None:
    fake = everlasting()
    fake.routes[LEAGUES_2026][0]["settings"]["draft_rounds"] = None

    assert run.error(fake, *trade("2027 1st", "Wire")) == NO_ROUNDS


@pytest.mark.parametrize("part", ["traded_picks", "drafts"])
def test_picks_that_cannot_be_read_stop_the_report(run: Run, part: str) -> None:
    """As for the rosters: a team's picks are not left out without a word."""
    fake = everlasting()
    del fake.routes[f"/league/{LEAGUE_ID}/{part}"]

    for command in (["values", *DYNASTY], trade("2028 1st", "Wire")):
        assert "Sleeper" in run.error(fake, *command)


def test_a_trade_without_a_pick_reads_none_and_says_nothing_of_one(run: Run) -> None:
    fake = everlasting()

    out = run(fake, *trade("Rush", "Wire"))

    assert not [path for path in fake.requests if "traded_picks" in path or "drafts" in path]
    assert "  Value above a replacement player                    Value    Later    Total\n" in out
    for note in TRADE_NOTES:
        assert note not in out


def test_two_dynasty_leagues_each_list_their_own_picks(run: Run) -> None:
    fake = everlasting()
    fake.routes[LEAGUES_2026][1]["settings"] |= {"type": 2, "draft_rounds": 1}
    fake.routes |= {
        f"/league/{OTHER_LEAGUE_ID}/traded_picks": [pick_json(2027, 1, 1, 2)],
        f"/league/{OTHER_LEAGUE_ID}/drafts": [],
    }

    out = run(fake, "values")

    first, second = out.split("One Year League (2026)")
    assert your_picks(first) == YOURS
    assert [line.split("  ")[0] for line in your_picks(second)] == [
        "2028 1st",
        "2029 1st",
        your_picks(second)[-1],
    ]
    assert your_picks(second)[-1].startswith("Your 2 picks are worth ")
    # The notes come once, after every league.
    assert out.count(TABLE_NOTES[0]) == 1


def drafted_rookie(fake: FakeSleeper, league_id: str = RENEWED_ID, *, keeper: bool = False) -> None:
    """The league's 2027 rookie draft is over: the owner took a rookie receiver with the
    draft's first pick, from the rival, and he has yet to play. Team 3 kept a veteran."""
    fake.routes["/players/nfl"]["301"] = {
        "player_id": "301",
        "first_name": "New",
        "last_name": "Rookie",
        "full_name": "New Rookie",
        "position": "WR",
        "fantasy_positions": ["WR"],
        "team": "KC",
        "status": "Active",
        "active": True,
        "injury_status": None,
        "birth_date": "2005-10-01",
        "years_exp": 0,
    }
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]["players"].append("301")
    draft = {
        "draft_id": "7",
        "season": "2027",
        "type": "snake",
        "status": "complete",
        "settings": {"rounds": 2, "teams": 3},
        "draft_order": {"a user": 1},
    }
    fake.routes[f"/league/{league_id}/drafts"] = [draft]
    fake.routes["/draft/7"] = draft | {"slot_to_roster_id": {"1": 2, "2": 3, "3": 1}}
    fake.routes["/draft/7/picks"] = [
        {"player_id": "301", "pick_no": 1, "round": 1, "draft_slot": 1, "is_keeper": keeper},
        {"player_id": "204", "pick_no": 2, "round": 1, "draft_slot": 2, "is_keeper": True},
    ]


def after_the_rookie_draft(run: Run, **drafted: Any) -> tuple[FakeSleeper, Dataset]:
    fake = everlasting(PRESEASON)
    renew(fake)
    run.now = datetime(2027, 8, 20, 12, tzinfo=UTC)
    drafted_rookie(fake, **drafted)
    return fake, with_2027(season_dataset())


def rookie_row(out: str) -> list[str]:
    return next(line for line in out.splitlines() if "New Rookie" in line).split()


def test_a_drafted_rookie_counts_his_pick_until_he_plays(run: Run) -> None:
    fake, data = after_the_rookie_draft(run)

    out = run(fake, "values", *DYNASTY, data=data)
    traded = run(fake, *trade("New Rookie", "Wire"), data=data)

    # Nothing this season, and after it what the draft's first pick counted before the draft.
    assert rookie_row(out)[:12] == [
        *("New", "Rookie", "(WR,", "KC)", "[pick", "2027", "1.01]"),
        *("0.0", "+0.0", "0", "wk", "-"),
    ]
    assert rookie_row(out)[12:14] == ["+152.4", "+152.4"]
    assert DRAFTED_NOTE in out
    assert "    Give   New Rookie (WR, KC) [pick 2027 1.01]" in traded
    assert DRAFTED_NOTE in traded


@pytest.mark.parametrize("why", ["keeper", "not a rookie draft", "capped", "a free agent"])
def test_a_rookie_not_taken_with_a_rookie_pick_counts_nothing_until_he_plays(
    run: Run, why: str
) -> None:
    fake, data = after_the_rookie_draft(run, keeper=why == "keeper")
    capped_seasons = ("--seasons", "3") if why == "capped" else ()
    if why == "a free agent":
        # Nobody took him in the draft: he was picked up after it.
        fake.routes["/draft/7/picks"] = fake.routes["/draft/7/picks"][1:]
    if why == "not a rookie draft":
        # The renewed league's only draft fills whole rosters.
        fake.routes["/draft/7"]["settings"]["rounds"] = 15
        fake.routes[f"/league/{RENEWED_ID}/drafts"][0]["settings"]["rounds"] = 15

    out = run(fake, "values", *DYNASTY, *capped_seasons, data=data)

    assert "New Rookie (WR, KC) [pick" not in out
    assert DRAFTED_NOTE not in out


def standings(fake: FakeSleeper, league_id: str = LEAGUE_ID, **wins: int) -> None:
    """Give the dynasty league's three teams these wins over a regular season of 14 games:
    `owner`, `rival` and `third`, with the points in the same order."""
    rosters = fake.routes[f"/league/{league_id}/rosters"]
    for roster, key in zip(rosters, ("owner", "rival", "third"), strict=True):
        won = wins[key]
        roster["settings"] = roster["settings"] | {
            "wins": won,
            "losses": 14 - won,
            "ties": 0,
            "fpts": 1000 + 30 * won,
        }


def test_the_next_draft_s_picks_fall_by_the_final_standings(run: Run) -> None:
    """The regular season is over: the third team finishes last and picks first, the owner
    second, and the rival, who finishes first, last."""
    fake = everlasting()
    standings(fake, owner=8, rival=11, third=3)

    out = run(fake, "values", *DYNASTY)
    trade_out = run(fake, *trade("2027 1st from Rival", "2027 1st from Team 3"))

    # Each a pick's worth at that place; the later drafts' are the round's plain average.
    assert your_picks(out) == [
        "2027 1st (likely 1.02)                      +99.6        -        -",
        "2027 1st from Rival Manager (likely 1.03)    +80.3        -        -",
        *YOURS[2:-1],
        "Your 6 picks are worth +533.2 in all.",
    ]
    assert "  You get the 2027 1st (likely 1.01).\n" in trade_out
    assert (
        "    Get    2027 1st (likely 1.01)                         -   +152.4   +152.4\n"
        in trade_out
    )
    assert (
        "    The 2027 1st from Team 3 counts the 1st place in its round, where Team 3's place in "
        "the standings puts it.\n"
    ) in trade_out


def test_teams_level_on_record_and_points_share_their_places(run: Run) -> None:
    fake = everlasting()
    standings(fake, owner=8, rival=8, third=3)

    out = run(fake, "values", *DYNASTY)

    # The owner's pick and the rival's are each the 2nd or the 3rd: worth the same.
    assert your_picks(out)[:2] == [
        "2027 1st                                    +89.9    +80.3    +99.6",
        "2027 1st from Rival Manager                 +89.9    +80.3    +99.6",
    ]


def test_between_seasons_the_renewed_league_s_draft_falls_by_last_season_s_standings(
    run: Run,
) -> None:
    fake = everlasting(PRESEASON)
    standings(fake, owner=8, rival=11, third=3)
    renew(fake)
    # Sleeper starts the renewed league's records again.
    fake.routes[f"/league/{RENEWED_ID}/rosters"] = [
        roster | {"settings": roster["settings"] | {"wins": 0, "losses": 0, "ties": 0}}
        for roster in fake.routes[f"/league/{LEAGUE_ID}/rosters"]
    ]
    run.now = datetime(2027, 8, 20, 12, tzinfo=UTC)

    out = run(fake, "values", *DYNASTY, data=with_2027(season_dataset()))

    assert [line.split("  ")[0] for line in your_picks(out)[:2]] == [
        "2027 1st (likely 1.02)",
        "2027 1st from Rival Manager (likely 1.03)",
    ]


@pytest.mark.parametrize("change", ["another team", "uneven records"])
def test_standings_that_cannot_say_leave_the_round_s_average(run: Run, change: str) -> None:
    fake = everlasting(PRESEASON)
    standings(fake, owner=8, rival=11, third=3)
    renew(fake)
    rosters = [dict(roster) for roster in fake.routes[f"/league/{LEAGUE_ID}/rosters"]]
    if change == "another team":
        rosters[2] = rosters[2] | {"roster_id": 4}
    else:
        rosters[2] = rosters[2] | {"settings": rosters[2]["settings"] | {"losses": 10}}
    fake.routes[f"/league/{LEAGUE_ID}/rosters"] = rosters
    fake.routes[f"/league/{RENEWED_ID}/rosters"] = [
        roster | {"roster_id": index}
        for index, roster in enumerate(fake.routes[f"/league/{RENEWED_ID}/rosters"], start=1)
    ]
    run.now = datetime(2027, 8, 20, 12, tzinfo=UTC)

    out = run(fake, "values", *DYNASTY, data=with_2027(season_dataset()))

    assert your_picks(out)[0] == f"2027 1st                                 {FIRST_ROUND}"
