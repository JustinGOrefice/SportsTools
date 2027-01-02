from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from sportstools.bets.models import Bet
from sportstools.exposure.tally import (
    Spanning,
    Stake,
    Unstarted,
    game_of,
    games_spanned,
    is_over,
    stakes,
    tally,
    to_win,
)
from sportstools.lineup.matchup import GAME_LENGTH, Basis, Entry, Side
from sportstools.lineup.matchup_report import NO_OPPONENT, NO_TEAM
from sportstools.lineup.survival import survival_swing
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.models import Player
from tests.bets.builders import bet, settled
from tests.exposure.builders import (
    GAMES,
    LATE,
    SCHEDULE,
    cutting,
    report,
    skipped,
    starter,
    team,
)
from tests.lineup.builders import KICKOFF

KC_GAME, LATE_GAME, UNTIMED_GAME, THURSDAY_GAME, LAST_WEEK = GAMES
SUNDAY = datetime(2026, 12, 20, 13, tzinfo=PENNSYLVANIA)


def wager(**fields: Any) -> Bet:
    """An open bet on KC to cover in this week's Sunday game, unless the fields say otherwise."""
    return bet(**({"kickoff": KICKOFF} | fields))


def prop(player: str, **fields: Any) -> Bet:
    """An open prop on a player's passing yards, on this week's Sunday game of KC and DAL."""
    values = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": player}
    return wager(**(values | fields))


def summary(held: tuple[Stake, ...]) -> list[tuple[str, str, float]]:
    return [(stake.league, stake.player.name, stake.to_come) for stake in held]


def test_each_starter_rides_on_his_game_for_you_or_against_you() -> None:
    alpha = team(
        "Alpha League",
        [
            starter("Backer", "KC", 10.0),
            starter("Carrier", "DAL", 18.0),
            starter("Wade", "MIA", 9.0),
        ],
        [starter("Rival Back", "KC", 12.0)],
    )

    found = tally(report(alpha), SCHEDULE, None)

    first, late = found.games
    assert (first.game, late.game) == (KC_GAME, LATE_GAME)
    # The most points to come first.
    assert summary(first.mine) == [
        ("Alpha League", "Carrier", 18.0),
        ("Alpha League", "Backer", 10.0),
    ]
    assert summary(first.theirs) == [("Alpha League", "Rival Back", 12.0)]
    assert (first.mine_to_come, first.theirs_to_come) == (28.0, 12.0)
    assert not first.on
    assert summary(late.mine) == [("Alpha League", "Wade", 9.0)]
    assert late.theirs == ()
    assert (found.season, found.week, found.left_out, found.players) == (2026, 15, (), ())


def test_a_starter_who_will_not_score_rides_on_nothing() -> None:
    mine = [
        starter("Hurt", "KC", 0.0, basis=Basis.OUT, injury_status="Out"),
        starter("Idle", "SEA", 0.0, basis=Basis.BYE, bye=True),
        starter("Free", "KC", 0.0, basis=Basis.NO_TEAM),
        starter("Shield", "KC", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
        Entry("FLEX", None, Basis.EMPTY, 0.0),
    ]

    found = tally(report(team("Alpha League", mine, [])), SCHEDULE, None)

    # A team defence has no projection and plays all the same.
    (game,) = found.games
    assert summary(game.mine) == [("Alpha League", "Shield", 0.0)]
    assert game.mine[0].basis is Basis.UNPROJECTED


def test_a_starter_in_a_game_on_now_counts_for_what_is_left() -> None:
    playing = starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)
    now = KICKOFF + timedelta(hours=1)

    found = tally(report(team("Alpha League", [playing], []), now=now), SCHEDULE, None)

    (game,) = found.games
    assert game.on
    (stake,) = game.mine
    assert (stake.to_come, stake.so_far, stake.basis) == (7.5, 4.25, Basis.LIVE)


def test_a_game_that_is_over_is_left_out() -> None:
    mine = [starter("Done", "NYJ", 9.5, basis=Basis.SCORED), starter("Backer", "KC", 10.0)]
    now = KICKOFF + GAME_LENGTH

    found = tally(report(team("Alpha League", mine, []), now=now), SCHEDULE, None)

    # The one o'clock game is over by now too, and the late game has no starter.
    assert found.games == ()


def test_is_over_by_the_result_or_by_the_clock() -> None:
    assert is_over(THURSDAY_GAME, SUNDAY)
    assert not is_over(KC_GAME, KICKOFF + GAME_LENGTH - timedelta(minutes=1))
    assert is_over(KC_GAME, KICKOFF + GAME_LENGTH)
    assert not is_over(UNTIMED_GAME, KICKOFF + timedelta(days=30))


def test_a_game_without_a_kickoff_time_comes_last() -> None:
    mine = [starter("Lion", "DET", 8.0), starter("Wade", "MIA", 9.0), starter("Backer", "KC", 10)]

    found = tally(report(team("Alpha League", mine, [])), SCHEDULE, None)

    assert [game.game for game in found.games] == [KC_GAME, LATE_GAME, UNTIMED_GAME]


def test_a_player_in_more_than_one_lineup_is_listed_with_each() -> None:
    teams = [
        team("Alpha League", [starter("Quinn", "KC", 19.5), starter("Solo", "KC", 3.0)], []),
        team("Beta League", [starter("Quinn", "KC", 18.0)], [starter("Twice", "DAL", 7.0)]),
        team("Gamma League", [starter("Twice", "DAL", 8.0)], [starter("Quinn", "KC", 19.5)]),
    ]

    found = tally(report(*teams), SCHEDULE, None)

    # Solo starts only once, so he is not listed.
    quinn, twice = found.players
    assert quinn.player.name == "Quinn"
    assert quinn.places == 3
    # Alpha League is all but won whatever he scores, so Beta League, where his score moves
    # the chance to win more, comes first.
    assert summary(quinn.mine) == [("Beta League", "Quinn", 18.0), ("Alpha League", "Quinn", 19.5)]
    assert summary(quinn.theirs) == [("Gamma League", "Quinn", 19.5)]
    assert summary(twice.mine) == [("Gamma League", "Twice", 8.0)]
    assert summary(twice.theirs) == [("Beta League", "Twice", 7.0)]


def test_players_in_as_many_lineups_come_by_their_points_for_you() -> None:
    teams = [
        team("Alpha League", [starter("Low", "KC", 5.0), starter("High", "MIA", 15.0)], []),
        team("Beta League", [starter("Low", "KC", 5.0), starter("High", "MIA", 15.0)], []),
    ]

    found = tally(report(*teams), SCHEDULE, None)

    assert [player.player.name for player in found.players] == ["High", "Low"]


def test_in_a_league_that_cuts_a_team_each_week_only_your_starters_ride() -> None:
    cut = cutting(
        "Alpha League",
        [starter("Backer", "KC", 10.0), starter("Wade", "MIA", 9.0)],
        [starter("Rival Back", "KC", 12.0)],
        [starter("Other End", "MIA", 20.0)],
    )
    outlook = cut.survival
    assert outlook is not None

    found = tally(report(cut), SCHEDULE, None)

    first, late = found.games
    (backer,) = first.mine
    assert (first.theirs, late.theirs, found.left_out) == ((), (), ())
    assert (backer.player.name, backer.to_come, backer.survival) == ("Backer", 10.0, True)
    assert backer.swing == survival_swing(outlook, backer.player.player_id)
    assert backer.swing is not None
    assert backer.swing.low < outlook.chance < backer.swing.high
    assert [stake.player.name for stake in late.mine] == ["Wade"]
    assert next(stakes("Alpha League", outlook.mine)).survival is False


def test_a_league_without_a_matchup_is_left_out_with_the_reason() -> None:
    found = tally(
        report(skipped("Alpha League", NO_TEAM), skipped("Beta League", NO_OPPONENT)),
        SCHEDULE,
        [],
    )

    assert [(item.league, item.reason) for item in found.left_out] == [
        ("Alpha League", NO_TEAM),
        ("Beta League", NO_OPPONENT),
    ]
    assert found.games == ()
    assert found.open_bets == ()


def test_an_open_bet_rides_on_its_game() -> None:
    on_kc = wager(id=1)

    found = tally(report(), SCHEDULE, [on_kc, settled("won", id=2, kickoff=KICKOFF)])

    (game,) = found.games
    assert game.game == KC_GAME
    assert game.bets == (on_kc,)
    assert (game.mine, game.theirs) == ((), ())
    assert game.staked == 20.0
    assert game.to_win == pytest.approx(18.18, abs=0.005)
    # A settled bet rides on nothing.
    assert found.open_bets == (on_kc,)
    assert found.other_bets == ()


def test_a_bet_in_the_owners_words_is_tied_by_a_nickname_and_the_day() -> None:
    typed = wager(event="Cowboys @ Chiefs", kickoff="2026-12-20", event_id=None)
    one_team = wager(event="Chiefs team total", kickoff="2026-12-20", market="team_totals")
    same_game = wager(event="Same-game parlay: Chiefs and Cowboys", market="parlay", point=None)

    assert game_of(typed, GAMES) == KC_GAME
    assert game_of(one_team, GAMES) == KC_GAME
    assert game_of(same_game, GAMES) == KC_GAME


@pytest.mark.parametrize(
    "fields",
    [
        # Without a kickoff, the week is unknown.
        {"kickoff": None},
        # Another sport.
        {"sport": "basketball_nba"},
        # Another day than the game's.
        {"kickoff": "2026-12-21"},
        # A parlay kicking off on no day of its games.
        {"event": "Parlay: Chiefs and Dolphins", "market": "parlay", "kickoff": "2026-12-21"},
        # A parlay with a leg in a game nobody plays this week.
        {"event": "Parlay: Chiefs and Cardinals", "market": "parlay", "point": None},
        # A parlay without a kickoff.
        {"event": "Parlay: Chiefs and Dolphins", "market": "parlay", "kickoff": None},
        # No NFL team at all.
        {"event": "Made-up Bowl"},
        # A game nobody plays this week.
        {"event": "Arizona Cardinals at Denver Broncos"},
    ],
)
def test_a_bet_that_cannot_be_tied_to_one_game_is_kept_apart(fields: dict[str, object]) -> None:
    loose = wager(**fields)

    found = tally(report(), SCHEDULE, [loose])

    assert game_of(loose, GAMES) is None
    assert found.games == ()
    assert found.other_bets == (loose,)


def test_a_bet_on_a_game_that_is_over_is_kept_apart() -> None:
    thursday = wager(event="New York Jets at Seattle Seahawks", kickoff=THURSDAY_GAME.kickoff)

    found = tally(report(), SCHEDULE, [thursday])

    assert game_of(thursday, GAMES) == THURSDAY_GAME
    assert found.games == ()
    assert found.other_bets == (thursday,)


def test_a_bonus_bet_puts_none_of_your_own_money_at_risk() -> None:
    bonus = wager(bonus_bet=True, odds=150, stake=10)

    found = tally(report(), SCHEDULE, [bonus])

    (game,) = found.games
    assert game.staked == 0.0
    assert game.to_win == 15.0
    assert to_win(bet(odds=-200, stake=30)) == 15.0


def test_a_boosted_bet_would_win_its_boosted_profit() -> None:
    assert to_win(bet(odds=-200, stake=30, boost=50)) == 22.5
    assert to_win(bet(odds=-200, stake=30, boost=50, boost_cap=5)) == 20.0


def test_without_the_bet_log_no_bet_is_counted() -> None:
    found = tally(report(), SCHEDULE, None)

    assert found.open_bets is None
    assert found.other_bets == ()
    assert found.games == ()


@pytest.mark.parametrize(
    ("starting", "typed"),
    [
        ("José Sample", "Jose Sample"),
        ("Jose Sample", "José Sample"),
        ("D.J. Sample-Smith Jr.", "DJ Sample Smith"),
        ("Pat Sample", "Pat Sample, Jr."),
    ],
)
def test_a_bet_is_on_a_starter_whichever_way_his_name_is_written(starting: str, typed: str) -> None:
    alpha = team("Alpha League", [starter(starting, "KC", 9.0)], [])
    on_him = prop(typed, id=1)
    with_him = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": typed}, id=2)

    found = tally(report(alpha), SCHEDULE, [on_him, with_him])

    (player,) = found.players
    assert player.player.name == starting
    assert (player.bets, player.parlays) == ((on_him,), (with_him,))
    assert found.unstarted == ()


def test_a_starter_who_will_not_score_is_in_a_lineup_whichever_way_he_is_written() -> None:
    hurt = starter("José Sample", "KC", 0.0, basis=Basis.OUT, injury_status="Out")
    legs = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": "Jose Sample Jr."}, id=2)
    bets = [prop("Jose Sample Jr.", id=1), legs]
    cut = cutting("Alpha League", [hurt], [starter("Other End", "MIA", 20.0)])

    for each in (team("Alpha League", [hurt], []), cut):
        found = tally(report(each), SCHEDULE, bets)
        assert found.unstarted == ()


@pytest.mark.parametrize("names", [("José Sample", "Jose Sample"), ("Jose Sample", "José Sample")])
def test_a_player_in_no_lineup_is_listed_once_whichever_way_he_is_written(
    names: tuple[str, str],
) -> None:
    first, second = (prop(name, id=number) for number, name in enumerate(names, 1))
    legs = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": "José Sample"}, id=3)

    found = tally(report(), SCHEDULE, [first, second, legs])

    # By the name of the first bet on him.
    assert found.unstarted == (Unstarted(names[0], KC_GAME, (first, second), (legs,)),)


def test_players_in_no_lineup_are_in_order_of_name_with_an_accent_or_without() -> None:
    bets = [prop(name) for name in ("Zed Sample", "Élan Sample", "Abe Sample")]

    found = tally(report(), SCHEDULE, bets)

    assert [item.name for item in found.unstarted] == ["Abe Sample", "Élan Sample", "Zed Sample"]


def test_two_names_with_no_plain_letter_are_two_players() -> None:
    first = prop("李明", id=1)
    second = prop("王芳", id=2)

    found = tally(report(), SCHEDULE, [first, second])

    assert {item.name: item.bets for item in found.unstarted} == {
        "李明": (first,),
        "王芳": (second,),
    }


def test_a_prop_rides_on_its_player_and_on_his_game() -> None:
    alpha = team("Alpha League", [starter("Quinn Backer", "KC", 19.5, position="QB")], [])
    on_him = prop("QUINN BACKER", id=4)
    on_nobody = prop("Not Started", id=5)

    found = tally(report(alpha), SCHEDULE, [on_him, on_nobody])

    (game,) = found.games
    assert game.bets == (on_him, on_nobody)
    # One lineup and one prop are two places, so he is listed.
    (player,) = found.players
    assert player.player.name == "Quinn Backer"
    assert (player.bets, player.places, player.staked) == ((on_him,), 2, 20.0)
    assert player.to_win == pytest.approx(18.18, abs=0.005)


def test_a_prop_in_other_words_is_tied_to_its_game_through_its_player() -> None:
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    typed = prop("Wade Receiver", event="Receiving yards", kickoff=LATE)
    undated = prop("Wade Receiver", id=2, event="Receiving yards", kickoff=None)

    found = tally(report(alpha), SCHEDULE, [typed, undated])

    (game,) = found.games
    assert (game.game, game.bets) == (LATE_GAME, (typed,))
    assert found.players[0].bets == (typed,)
    # Without a kickoff, the week is unknown.
    assert found.other_bets == (undated,)


@pytest.mark.parametrize(
    "fields",
    [
        # Another sport, on the same Sunday, with a player who shares a starter's name.
        {"sport": "basketball_nba", "event": "Made-up Hoops at Other Hoops"},
        # A game the week has not got.
        {"event": "Arizona Cardinals at Denver Broncos"},
    ],
)
def test_a_prop_apart_from_every_game_is_not_tied_to_a_player_either(
    fields: dict[str, object],
) -> None:
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    apart = prop("Wade Receiver", **fields)

    found = tally(report(alpha), SCHEDULE, [apart])

    (game,) = found.games
    assert game.bets == ()
    assert found.players == ()
    assert found.other_bets == (apart,)


def test_a_prop_is_not_tied_to_a_player_outside_its_game() -> None:
    # The bet is on the KC game, and the only Wade Receiver plays in the late game.
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    elsewhere = prop("Wade Receiver")

    found = tally(report(alpha), SCHEDULE, [elsewhere])

    first, late = found.games
    assert (first.game, first.bets) == (KC_GAME, (elsewhere,))
    assert (late.game, late.bets) == (LATE_GAME, ())
    assert found.players == ()


def test_a_prop_on_a_name_two_starters_share_is_tied_to_neither() -> None:
    first = starter("Same Name", "KC", 10.0)
    second = starter("Same Name", "DAL", 8.0)
    assert second.player is not None
    second = replace(second, player=replace(second.player, player_id="same-name-2"))
    shared = prop("Same Name")

    found = tally(report(team("Alpha League", [first], [second])), SCHEDULE, [shared])

    (game,) = found.games
    assert game.bets == (shared,)
    assert found.players == ()


def parlay(event: str, **fields: Any) -> Bet:
    """An open parlay that kicks off with this week's Sunday games."""
    values = {"event": event, "market": "parlay", "selection": "Every leg", "point": None}
    return wager(**(values | {"odds": 250, "stake": 10} | fields))


def test_a_parlay_rides_whole_on_each_game_it_spans() -> None:
    two_games = parlay("Parlay: Chiefs and Dolphins", id=3)
    single = wager(id=1)

    found = tally(report(), SCHEDULE, [single, two_games])

    first, late = found.games
    spanned = Spanning(two_games, (KC_GAME, LATE_GAME))
    assert (first.game, first.bets, first.spanning) == (KC_GAME, (single,), (spanned,))
    assert (late.game, late.bets, late.spanning) == (LATE_GAME, (), (spanned,))
    # Counted apart from the bets on one game alone.
    assert (first.staked, late.staked) == (20.0, 0.0)
    assert (late.spanning_staked, late.spanning_to_win) == (10.0, 25.0)
    assert found.other_bets == ()


def test_a_parlay_with_a_leg_that_is_over_rides_on_the_games_left() -> None:
    # The Jets played on Thursday, and the parlay is still open, so it rides on the Chiefs.
    with_jets = parlay("Parlay: Chiefs and Jets")

    found = tally(report(), SCHEDULE, [with_jets])

    (game,) = found.games
    assert game.game == KC_GAME
    assert game.spanning == (Spanning(with_jets, (THURSDAY_GAME, KC_GAME)),)
    assert found.other_bets == ()


def test_a_parlay_spans_games_on_another_day_than_its_kickoff() -> None:
    # Logged with its last leg's kickoff, in the late game, and a leg in the untimed game.
    later = parlay("Parlay: Chiefs, Dolphins and Lions", kickoff=LATE)

    assert games_spanned(later, GAMES[:4]) == (KC_GAME, LATE_GAME, UNTIMED_GAME)
    # A bet on one game spans none, and an open parlay of the week before is not this week's.
    assert games_spanned(parlay("Chiefs and Cowboys"), GAMES) == ()
    last_week = parlay("Chiefs and Dolphins", kickoff=KICKOFF - timedelta(weeks=1))
    assert games_spanned(last_week, GAMES[:4]) == ()
    assert games_spanned(parlay("Chiefs and Dolphins", sport="basketball_nba"), GAMES) == ()


NBA = "basketball_nba"
NCAAB = "basketball_ncaab"
CHIEFS_LEG = {"event": "Dallas Cowboys at Kansas City Chiefs"}
DOLPHINS_LEG = {"event": "Buffalo Bills at Miami Dolphins", "kickoff": LATE}
HOOPS_LEG = {"event": "Made-up Hoops at Sample City", "sport": NBA}
# A college team that has an NFL team's nickname in its own.
COLLEGE_LEG = {"event": "Penn State Nittany Lions at Made-up State", "sport": NCAAB}


def matched(*legs: dict[str, Any], **fields: Any) -> Bet:
    """An open parlay with these legs matched to their games, as the Promotions page logs one:
    its game is every leg's in words, and its sport and its kickoff are the first leg's."""
    each: list[dict[str, Any]] = [
        {"event_id": f"game-{number}", "kickoff": KICKOFF, "market": "h2h", "selection": "A side"}
        | leg
        for number, leg in enumerate(legs)
    ]
    text = fields.pop("event", " + ".join(dict.fromkeys(leg["event"] for leg in each)))
    values = {"leg_count": len(legs), "legs": each, "event_id": None}
    return parlay(text, **(values | fields))


def rides(*bets: Bet) -> dict[str, tuple[list[int], list[int]]]:
    """Each game with a bet on it, by its home team: the bets on it alone and those across it
    and others, by number."""
    found = tally(report(), SCHEDULE, list(bets))
    return {
        stakes.game.home: (
            [bet.id for bet in stakes.bets],
            [item.bet.id for item in stakes.spanning],
        )
        for stakes in found.games
    }


def test_a_college_team_that_shares_a_nickname_does_not_name_the_nfl_team() -> None:
    college = matched(CHIEFS_LEG, COLLEGE_LEG)

    # Green Bay at Detroit is on this week, and the parlay has nothing to do with it.
    assert rides(college) == {"KC": ([], [1])}
    (game,) = tally(report(), SCHEDULE, [college]).games
    assert game.spanning == (Spanning(college, (KC_GAME,), elsewhere=1),)


@pytest.mark.parametrize("other", [HOOPS_LEG, COLLEGE_LEG], ids=["nba", "shared nickname"])
def test_a_parlay_whose_first_leg_is_another_sport_is_on_its_nfl_game(
    other: dict[str, Any],
) -> None:
    # Its sport and its kickoff are the first leg's, on the Saturday. The NFL leg has its own.
    saturday = KICKOFF - timedelta(days=1)
    first = other | {"kickoff": saturday, "sport": None}
    second = DOLPHINS_LEG | {"sport": "americanfootball_nfl"}
    mixed = matched(first, second, sport=other["sport"], kickoff=saturday)

    assert rides(mixed) == {"MIA": ([], [1])}


def test_a_parlay_on_other_sports_alone_is_on_no_game() -> None:
    hoops = matched(HOOPS_LEG, COLLEGE_LEG, sport=NBA)

    found = tally(report(), SCHEDULE, [hoops])

    assert found.games == ()
    assert found.other_bets == (hoops,)


def test_a_parlay_on_two_nfl_games_rides_on_each_and_its_money_counts_once() -> None:
    three = matched(CHIEFS_LEG, CHIEFS_LEG | {"market": "totals"}, DOLPHINS_LEG)

    found = tally(report(), SCHEDULE, [three])

    first, late = found.games
    assert first.spanning == late.spanning == (Spanning(three, (KC_GAME, LATE_GAME)),)
    # Two of its legs are on one game, which counts its stake once.
    assert (first.spanning_staked, late.spanning_staked) == (10.0, 10.0)
    assert (first.staked, late.staked) == (0.0, 0.0)
    assert found.open_bets == (three,)
    assert found.other_bets == ()


def test_a_same_game_parlay_is_on_its_game_alone() -> None:
    same_game = matched(CHIEFS_LEG, CHIEFS_LEG | {"market": "totals"})

    assert rides(same_game) == {"KC": ([1], [])}


def test_a_parlay_with_a_leg_in_another_week_is_on_this_week_s_game() -> None:
    next_week = DOLPHINS_LEG | {"kickoff": LATE + timedelta(weeks=1)}
    # The Cardinals play in none of the week's games.
    unlisted = {"event": "Arizona Cardinals at Denver Broncos"}

    # The kickoff the parlay was logged with is not looked at: each leg has its own.
    later = matched(CHIEFS_LEG, next_week, unlisted, kickoff=KICKOFF - timedelta(weeks=1))

    (game,) = tally(report(), SCHEDULE, [later]).games
    assert game.spanning == (Spanning(later, (KC_GAME,), elsewhere=2),)
    assert rides(matched(next_week, unlisted)) == {}


def test_a_parlay_with_some_legs_matched_is_on_the_games_they_are_on() -> None:
    # The words name the Dolphins too, but only the words of a parlay with no leg matched count.
    partly = matched(CHIEFS_LEG, event="Parlay: Chiefs and Dolphins", leg_count=3)

    assert rides(partly) == {"KC": ([], [1])}
    (game,) = tally(report(), SCHEDULE, [partly]).games
    (item,) = game.spanning
    assert (item.games, item.elsewhere, item.unmatched) == ((KC_GAME,), 0, 2)


def test_a_bet_on_two_games_with_a_player_is_not_tied_to_him() -> None:
    # A prop in the owner's own words over two games, such as his yards in both. A parlay
    # has no player of its own: each of its legs names one.
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    both = prop("Wade Receiver", event="Chiefs and Dolphins: his yards in both")

    found = tally(report(alpha), SCHEDULE, [both])

    assert [game.spanning for game in found.games] == [(Spanning(both, (KC_GAME, LATE_GAME)),)] * 2
    assert found.players == ()
    assert found.unstarted == ()


def test_a_prop_on_a_player_in_no_lineup_is_listed_under_his_name() -> None:
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    first = prop("Bench Runner", id=4)
    second = prop("BENCH RUNNER", id=5, selection="Under")
    late = prop("Late Catcher", id=6, event="Buffalo Bills at Miami Dolphins", kickoff=LATE)
    typed = prop("Typed Runner", id=7, event="Rushing yards")

    found = tally(report(alpha), SCHEDULE, [late, first, second, typed])

    assert found.unstarted == (
        Unstarted("Bench Runner", KC_GAME, (first, second)),
        Unstarted("Late Catcher", LATE_GAME, (late,)),
    )
    assert (found.unstarted[0].staked, found.unstarted[0].to_win) == pytest.approx(
        (40.0, 36.36), abs=0.005
    )
    # Still on their games, and a prop in the owner's words on nobody's game stays apart.
    kc, miami = found.games
    assert (kc.bets, miami.bets) == ((first, second), (late,))
    assert found.other_bets == (typed,)


def test_a_prop_on_a_starter_who_will_not_score_is_not_one_in_no_lineup() -> None:
    hurt = starter("Hurt Back", "KC", 0.0, basis=Basis.OUT, injury_status="Out")
    on_him = prop("Hurt Back")

    found = tally(report(team("Alpha League", [hurt], [])), SCHEDULE, [on_him])

    (game,) = found.games
    assert game.bets == (on_him,)
    assert (found.players, found.unstarted) == ((), ())


def test_a_prop_on_your_starter_who_will_not_score_where_a_team_is_cut_is_in_a_lineup() -> None:
    """In a league that cuts the lowest score each week, a starter of yours who rides on
    nothing is still one of the week's starters."""
    hurt = starter("Hurt Back", "KC", 0.0, basis=Basis.OUT, injury_status="Out")
    on_him = prop("Hurt Back")
    cut = cutting("Alpha League", [hurt], [starter("Other End", "MIA", 20.0)])

    found = tally(report(cut), SCHEDULE, [on_him])

    (game,) = found.games
    assert game.bets == (on_him,)
    assert (found.players, found.unstarted) == ((), ())


QUINN = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": "Quinn Backer"}
WADE = QUINN | {"market": "player_reception_yds", "point": 60.5, "player": "Wade Receiver"}
RUNNER = QUINN | {"market": "player_rush_yds", "point": 40.5, "player": "Bench Runner"}


def held(*bets: Bet) -> dict[str, tuple[list[int], list[int]]]:
    """Each player listed, with Quinn Backer of KC and Wade Receiver of MIA the starters: the
    bets on him alone and the parlays with a leg on him, by number."""
    mine = [starter("Quinn Backer", "KC", 19.5, position="QB"), starter("Wade Receiver", "MIA", 9)]
    found = tally(report(team("Alpha League", mine, [])), SCHEDULE, list(bets))
    listed = {player.player.name: (player.bets, player.parlays) for player in found.players}
    listed |= {item.name: (item.bets, item.parlays) for item in found.unstarted}
    return {
        name: ([bet.id for bet in alone], [bet.id for bet in parlays])
        for name, (alone, parlays) in listed.items()
    }


def test_a_parlay_is_on_the_starter_a_leg_is_on() -> None:
    alpha = team("Alpha League", [starter("Quinn Backer", "KC", 19.5, position="QB")], [])
    on_him = prop("Quinn Backer", id=1)
    same_game = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN, id=2)

    found = tally(report(alpha), SCHEDULE, [on_him, same_game])

    (player,) = found.players
    assert (player.bets, player.parlays, player.places) == ((on_him,), (same_game,), 3)
    # The parlay's money is on every leg, so it is counted apart from the money on him alone.
    assert (player.staked, player.parlays_staked) == (20.0, 10.0)
    profits = pytest.approx((18.18, 25.0), abs=0.005)
    assert (player.to_win, player.parlays_to_win) == profits
    # One lineup and one parlay are two places, so the parlay alone lists him too.
    alone = held(same_game)
    assert alone == {"Quinn Backer": ([], [2])}


def test_a_parlay_counts_once_for_a_player_however_many_legs_are_on_him() -> None:
    touchdowns = {"market": "player_pass_tds", "point": 1.5}
    catches = {"market": "player_receptions", "point": 2.5}
    upper = {"player": "QUINN BACKER"}

    starting = held(matched(CHIEFS_LEG | QUINN, CHIEFS_LEG | QUINN | touchdowns | upper))
    benched = held(matched(CHIEFS_LEG | RUNNER, CHIEFS_LEG | RUNNER | catches))

    assert starting == {"Quinn Backer": ([], [1])}
    assert benched == {"Bench Runner": ([], [1])}


def test_a_parlay_over_several_games_is_on_a_player_in_each() -> None:
    three = held(matched(CHIEFS_LEG | QUINN, DOLPHINS_LEG | WADE, CHIEFS_LEG | RUNNER))
    # The legs matched so far say whom it is on while others are still to match.
    partly = held(matched(DOLPHINS_LEG | WADE, leg_count=3))

    assert three == {
        "Quinn Backer": ([], [1]),
        "Wade Receiver": ([], [1]),
        "Bench Runner": ([], [1]),
    }
    assert partly == {"Wade Receiver": ([], [1])}


def test_a_parlay_on_a_player_in_no_lineup_is_listed_under_his_name() -> None:
    late = DOLPHINS_LEG | RUNNER | {"player": "Late Catcher"}
    two_games = matched(CHIEFS_LEG | RUNNER, late, id=3)
    on_him = prop("BENCH RUNNER", id=4)

    found = tally(report(), SCHEDULE, [two_games, on_him])

    assert found.unstarted == (
        Unstarted("Bench Runner", KC_GAME, (on_him,), (two_games,)),
        Unstarted("Late Catcher", LATE_GAME, (), (two_games,)),
    )
    runner, _ = found.unstarted
    assert (runner.staked, runner.parlays_staked) == (20.0, 10.0)
    profits = pytest.approx((18.18, 25.0), abs=0.005)
    assert (runner.to_win, runner.parlays_to_win) == profits


def test_a_leg_in_another_sport_is_on_no_nfl_player() -> None:
    # A college team with an NFL team's nickname, which plays on the NFL game's day, and
    # players who share a name with a starter and with one in no lineup.
    college = {"event": "Made-up State Chiefs at Sample State"}
    named = held(
        matched(CHIEFS_LEG, *(college | {"sport": NCAAB} | each for each in (QUINN, RUNNER)))
    )
    # A leg that gives no sport is in the parlay's, and the NFL leg gives its own.
    in_nfl = {"sport": "americanfootball_nfl"}
    mixed = held(matched(college | QUINN, DOLPHINS_LEG | WADE | in_nfl, sport=NCAAB))

    assert named == {}
    assert mixed == {"Wade Receiver": ([], [1])}


def test_a_leg_whose_player_cannot_be_told_is_on_its_game_alone() -> None:
    first = starter("Same Name", "KC", 10.0)
    second = starter("Same Name", "DAL", 8.0)
    assert second.player is not None
    second = replace(second, player=replace(second.player, player_id="same-name-2"))
    hurt = starter("Hurt Back", "KC", 0.0, basis=Basis.OUT, injury_status="Out")
    legs = matched(
        # On a team, on a name two starters share, on a starter who will not score, and on one
        # who plays in another game than the leg's.
        CHIEFS_LEG,
        CHIEFS_LEG | QUINN | {"player": "Same Name"},
        CHIEFS_LEG | QUINN | {"player": "Hurt Back"},
        CHIEFS_LEG | WADE,
    )
    alpha = team("Alpha League", [first, hurt, starter("Wade Receiver", "MIA", 9.0)], [second])

    found = tally(report(alpha), SCHEDULE, [legs])

    assert [game.bets for game in found.games] == [(legs,), ()]
    assert (found.players, found.unstarted) == ((), ())


def test_a_leg_on_a_game_of_another_week_or_one_that_is_over_is_on_no_player() -> None:
    next_week = {"kickoff": LATE + timedelta(weeks=1)}
    two_weeks = held(
        matched(
            CHIEFS_LEG | QUINN, DOLPHINS_LEG | WADE | next_week, DOLPHINS_LEG | RUNNER | next_week
        )
    )
    thursday = {
        "event": "New York Jets at Seattle Seahawks",
        "kickoff": KICKOFF - timedelta(days=3),
    }
    played = held(matched(thursday | RUNNER, DOLPHINS_LEG | WADE))

    assert two_weeks == {"Quinn Backer": ([], [1])}
    assert played == {"Wade Receiver": ([], [1])}


FATHER, SON = "Pat Shooter", "Pat Shooter Jr."
ON_FATHER = prop(FATHER, id=1)
ON_SON = prop(SON, id=2)
LEG_ON_FATHER = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": FATHER}, id=3)
LEG_ON_SON = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": SON}, id=4)
ON_EACH = [ON_FATHER, ON_SON, LEG_ON_FATHER, LEG_ON_SON]


def listed(name: str, team: str | None) -> Player:
    """A made-up player as Sleeper's player list has him."""
    return Player(player_id=f"{name} of {team}", full_name=name, team=team)


def test_a_bet_on_a_father_or_a_son_is_on_the_starter_it_names() -> None:
    mine = [starter(FATHER, "KC", 10.0), starter(SON, "DAL", 12.0)]
    # The father starts in two leagues, and is one player.
    teams = [
        team("Alpha League", mine, []),
        team("Beta League", [], [starter(FATHER, "KC", 9.0)]),
    ]

    found = tally(report(*teams), SCHEDULE, ON_EACH)

    assert {each.player.name: (each.bets, each.parlays) for each in found.players} == {
        FATHER: ((ON_FATHER,), (LEG_ON_FATHER,)),
        SON: ((ON_SON,), (LEG_ON_SON,)),
    }
    assert found.unstarted == ()


def test_a_bet_on_a_starter_s_son_in_the_same_game_is_the_son_s_own() -> None:
    alpha = team("Alpha League", [starter(FATHER, "KC", 10.0)], [])

    found = tally(report(alpha), SCHEDULE, ON_EACH, [listed(FATHER, "KC"), listed(SON, "DAL")])

    (player,) = found.players
    assert (player.player.name, player.bets, player.parlays) == (
        FATHER,
        (ON_FATHER,),
        (LEG_ON_FATHER,),
    )
    assert found.unstarted == (Unstarted(SON, KC_GAME, (ON_SON,), (LEG_ON_SON,)),)


def test_a_parlay_with_a_leg_on_a_father_and_one_on_his_son_is_on_each() -> None:
    both = matched(*(CHIEFS_LEG | QUINN | {"player": name} for name in (FATHER, SON)))
    alpha = team("Alpha League", [starter(FATHER, "KC", 10.0)], [])

    found = tally(report(alpha), SCHEDULE, [both], [listed(SON, "DAL")])

    (player,) = found.players
    assert (player.player.name, player.parlays) == (FATHER, (both,))
    assert found.unstarted == (Unstarted(SON, KC_GAME, (), (both,)),)
    # Its money is counted once on the game.
    assert [game.staked for game in found.games] == [10.0]


@pytest.mark.parametrize("team_of_son", [None, "MIA", "NYJ", "ARI"])
def test_a_suffix_is_ignored_when_no_second_player_is_in_the_game(team_of_son: str | None) -> None:
    """A free agent, and a player in another game of the week or in none, is not in this one."""
    alpha = team("Alpha League", [starter(FATHER, "KC", 10.0)], [])
    players = [listed(FATHER, "KC"), listed(SON, team_of_son)]

    found = tally(report(alpha), SCHEDULE, ON_EACH, players)

    (player,) = found.players
    assert (player.bets, player.parlays) == ((ON_FATHER, ON_SON), (LEG_ON_FATHER, LEG_ON_SON))
    assert found.unstarted == ()


def test_a_name_that_fits_two_players_of_the_game_alike_is_on_neither() -> None:
    alpha = team("Alpha League", [starter("Pat Shooter Sr.", "KC", 10.0)], [])

    found = tally(report(alpha), SCHEDULE, [ON_FATHER, LEG_ON_FATHER], [listed(SON, "DAL")])

    (game,) = found.games
    assert game.bets == (ON_FATHER, LEG_ON_FATHER)
    assert (found.players, found.unstarted) == ((), ())


def test_a_starter_s_namesake_with_the_very_same_name_takes_none_of_his_bets() -> None:
    alpha = team("Alpha League", [starter(SON, "KC", 10.0)], [])

    # Written without the stop, he is the same by name all the same.
    found = tally(report(alpha), SCHEDULE, [ON_SON, LEG_ON_SON], [listed("Pat Shooter Jr", "DAL")])

    (player,) = found.players
    assert (player.bets, player.parlays) == ((ON_SON,), (LEG_ON_SON,))
    assert found.unstarted == ()


def test_a_bet_on_a_starter_s_namesake_in_another_game_is_on_neither() -> None:
    """With the very same name, which of the two starts cannot be told."""
    alpha = team("Alpha League", [starter(SON, "MIA", 10.0)], [])
    bare = "Pat Shooter Jr"
    leg = matched(CHIEFS_LEG, CHIEFS_LEG | QUINN | {"player": bare}, id=2)

    found = tally(report(alpha), SCHEDULE, [prop(bare), leg], [listed(bare, "KC")])

    assert (found.players, found.unstarted) == ((), ())


def test_a_bet_on_a_starter_who_will_not_score_is_not_on_his_son() -> None:
    hurt = starter(FATHER, "KC", 0.0, basis=Basis.OUT, injury_status="Out")
    alpha = team("Alpha League", [hurt, starter(SON, "DAL", 12.0)], [])

    found = tally(report(alpha), SCHEDULE, [ON_FATHER, LEG_ON_FATHER])

    assert (found.players, found.unstarted) == ((), ())


def test_a_father_and_a_son_in_no_lineup_are_listed_apart() -> None:
    players = [listed(FATHER, "KC"), listed(SON, "DAL")]

    found = tally(report(), SCHEDULE, ON_EACH, players)
    # With one of them alone in the game, a suffix is ignored.
    one = tally(report(), SCHEDULE, ON_EACH, players[1:])

    assert found.unstarted == (
        Unstarted(FATHER, KC_GAME, (ON_FATHER,), (LEG_ON_FATHER,)),
        Unstarted(SON, KC_GAME, (ON_SON,), (LEG_ON_SON,)),
    )
    assert one.unstarted == (
        Unstarted(FATHER, KC_GAME, (ON_FATHER, ON_SON), (LEG_ON_FATHER, LEG_ON_SON)),
    )


def test_a_name_that_fits_two_players_in_no_lineup_alike_is_listed_as_it_is() -> None:
    senior = "Pat Shooter Sr."
    bets = [ON_FATHER, ON_SON, prop(senior, id=3)]

    found = tally(report(), SCHEDULE, bets, [listed(SON, "DAL"), listed(senior, "KC")])

    assert [(item.name, item.bets) for item in found.unstarted] == [
        (FATHER, (bets[0],)),
        (SON, (bets[1],)),
        (senior, (bets[2],)),
    ]


@pytest.mark.parametrize("first", [0, 1])
def test_a_third_name_is_not_put_with_the_bets_on_the_father(first: int) -> None:
    third = "Pat Shooter II"
    bets = [ON_FATHER, prop(third, id=3)]
    order = bets if first == 0 else bets[::-1]

    found = tally(report(), SCHEDULE, order, [listed(FATHER, "KC"), listed(SON, "DAL")])

    assert {item.name: item.bets for item in found.unstarted} == {
        FATHER: (bets[0],),
        third: (bets[1],),
    }


@pytest.mark.parametrize(
    ("starting", "other", "bets"),
    [(FATHER, SON, (ON_SON, LEG_ON_SON)), (SON, FATHER, (ON_FATHER, LEG_ON_FATHER))],
)
def test_a_father_or_a_son_of_a_starter_in_another_game_is_in_no_lineup(
    starting: str, other: str, bets: tuple[Bet, Bet]
) -> None:
    alpha = team("Alpha League", [starter(starting, "MIA", 10.0)], [])
    on_him, with_him = bets

    known = tally(report(alpha), SCHEDULE, bets, [listed(other, "DAL")])
    # With no player of that name in the bet's game, he may be the starter all the same.
    unknown = tally(report(alpha), SCHEDULE, bets)

    assert known.unstarted == (Unstarted(other, KC_GAME, (on_him,), (with_him,)),)
    assert unknown.unstarted == ()
    assert known.players == unknown.players == ()


def test_a_starter_in_another_game_is_never_listed_as_one_in_no_lineup() -> None:
    alpha = team("Alpha League", [starter(SON, "MIA", 10.0)], [])

    found = tally(report(alpha), SCHEDULE, [ON_SON, LEG_ON_SON], [listed(FATHER, "KC")])

    assert (found.players, found.unstarted) == ((), ())


@pytest.mark.parametrize(
    ("team_of_son", "tied"),
    # In the starter's game, in another that day, in one with no time yet, and in none.
    [("DAL", False), ("BUF", False), ("DET", True), ("ARI", True)],
)
def test_a_prop_in_other_words_is_tied_through_the_starter_it_names(
    team_of_son: str, tied: bool
) -> None:
    alpha = team("Alpha League", [starter(FATHER, "KC", 10.0)], [])
    on_father = prop(FATHER, id=1, event="Passing yards")
    on_son = prop(SON, id=2, event="Passing yards")

    found = tally(report(alpha), SCHEDULE, [on_father, on_son], [listed(SON, team_of_son)])

    (player,) = found.players
    assert player.bets == ((on_father, on_son) if tied else (on_father,))
    assert found.other_bets == (() if tied else (on_son,))
    assert found.unstarted == ()


def test_a_prop_in_other_words_on_a_father_whose_game_is_over_is_not_on_his_son() -> None:
    now = KICKOFF + GAME_LENGTH
    mine = [starter(FATHER, "KC", 10.0), starter(SON, "MIA", 12.0)]
    on_father = prop(FATHER, event="Passing yards")

    found = tally(report(team("Alpha League", mine, []), now=now), SCHEDULE, [on_father])

    assert [game.game for game in found.games] == [LATE_GAME]
    assert found.players == ()
    assert found.other_bets == (on_father,)


def test_each_starter_is_weighed_by_how_far_his_score_moves_the_chance_to_win() -> None:
    # Level teams: the starter with the wider spread moves the chance most, so he comes
    # first though he has fewer points to come. Without a projection, he moves nothing.
    mine = [
        starter("Steady", "KC", 15.0),
        replace(starter("Wild", "KC", 10.0), spread=9.0),
        starter("Shield", "KC", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
    ]
    theirs = [replace(starter("Rival", "DAL", 25.0), spread=7.0)]

    found = tally(report(team("Alpha League", mine, theirs)), SCHEDULE, None)

    (game,) = found.games
    assert [stake.player.name for stake in game.mine] == ["Wild", "Steady", "Shield"]
    wild, steady, shield = game.mine
    assert wild.swing is not None
    assert steady.swing is not None
    assert wild.weight > steady.weight > 0
    assert (shield.swing, shield.weight) == (None, 0.0)
    (rival,) = game.theirs
    assert rival.swing is not None
    assert rival.swing.high < rival.swing.low


def test_a_stake_counted_without_its_matchup_has_no_swing() -> None:
    (stake,) = stakes("Alpha League", Side("Synthetic Squad", (starter("Solo", "KC", 9.0),)))

    assert (stake.swing, stake.weight) == (None, 0.0)
