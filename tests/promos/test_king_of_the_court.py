"""DraftKings' King of the Court: its settings, the bet it is played with and its report.
Every game, player and price here is made up."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

from sportstools.odds.models import Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NBA, NFL
from sportstools.promos import optimizer
from sportstools.promos.models import (
    AnyPromotion,
    KingOfTheCourt,
    PromoFileError,
    parse_promotions,
)
from sportstools.promos.night_leader import (
    ENTRANTS,
    LOWEST_CHANCE,
    POINTS_REBOUNDS_ASSISTS,
    lead_chances,
)
from sportstools.promos.optimizer import Recommendation, expected_figures, recommend
from sportstools.promos.plays import plays
from sportstools.promos.report import KING_NOTE, PromoReport, render_text
from tests.promos.builders import (
    NOW,
    UPDATED,
    at_two,
    book,
    event,
    moneyline,
    price,
    promotion,
)

TONIGHT = NOW + timedelta(hours=3)
LATE = NOW + timedelta(hours=6)
# One player's line: his name, its number, and its over and under in American odds.
Line = tuple[str, float, float, float | None]


def king(**settings: Any) -> KingOfTheCourt:
    values: dict[str, Any] = {
        "book": "draftkings",
        "stake": 5,
        "pool": 1_000_000,
        "min_odds": -200,
        "kickoff_from": NOW - timedelta(hours=10),
        "kickoff_to": NOW + timedelta(hours=10),
    }
    made = promotion("king_of_the_court", **(values | settings))
    assert isinstance(made, KingOfTheCourt)
    return made


def lines(*each: Line) -> Market:
    sides = []
    for player, point, over, under in each:
        sides.append(Outcome("Over", price(over), point, player))
        if under is not None:
            sides.append(Outcome("Under", price(under), point, player))
    return Market(POINTS_REBOUNDS_ASSISTS, UPDATED, tuple(sides))


CENTER: Line = ("Big Center", 46.5, -112, -112)
GUARD: Line = ("Star Guard", 42.5, -115, -108)
WING: Line = ("Third Wing", 34.5, -106, -118)
BENCH: Line = ("Bench Big", 14.5, -110, -114)


def game(*each: Line, number: int = 1, **overrides: Any) -> Event:
    """An NBA game with the same lines at both of the owner's books."""
    values: dict[str, Any] = {"sport": NBA, "kickoff": TONIGHT, "event_id": f"game-{number}"}
    books = [book("draftkings", lines(*each)), book("fanduel", lines(*each))] if each else []
    return event(*books, **(values | overrides))


SLATE = [game(CENTER, BENCH), game(GUARD, WING, number=2, kickoff=LATE)]


def found(entry: KingOfTheCourt, slate: list[Event], **settings: Any) -> Recommendation:
    (only,) = recommend([entry], {NBA: slate}, NOW, **settings)
    return only


def text(entry: KingOfTheCourt, slate: list[Event]) -> list[str]:
    return render_text(PromoReport(NOW, [found(entry, slate)])).splitlines()


def test_it_is_for_the_nba_with_the_tool_s_own_guess_at_who_enters() -> None:
    entry = king()

    assert entry.sports == (NBA,)
    assert entry.prop_markets == (POINTS_REBOUNDS_ASSISTS,)
    assert entry.main_markets == ()
    assert entry.entrants == ENTRANTS
    assert king(entrants=120_000).entrants == 120_000


def test_a_night_given_as_a_day_covers_its_late_games() -> None:
    (entry,) = parse_promotions(
        "[[promotion]]\n"
        'name = "Tuesday king"\n'
        'book = "draftkings"\n'
        'kind = "king_of_the_court"\n'
        "stake = 5\n"
        "pool = 1000000\n"
        "kickoff_from = 2026-12-15\n"
        "kickoff_to = 2026-12-15\n"
    )

    assert entry.covers(datetime.fromisoformat("2026-12-15T22:30:00-05:00"))
    assert not entry.covers(datetime.fromisoformat("2026-12-16T19:00:00-05:00"))


@pytest.mark.parametrize(
    ("settings", "says"),
    [
        ({"sport": NFL}, "King of the Court is on the NBA alone"),
        ({"markets": ["player_points"]}, "read from one market"),
        ({"games": ["Home"]}, "leave out games"),
        ({"kickoff_to": NOW + timedelta(days=3)}, "no more than a day apart"),
        ({"entrants": 0}, "greater than 0"),
        ({"pool": 0}, "greater than 0"),
    ],
)
def test_settings_it_cannot_be_valued_with_are_refused(settings: dict[str, Any], says: str) -> None:
    with pytest.raises(PromoFileError, match=says):
        king(**settings)


def test_it_needs_its_night() -> None:
    with pytest.raises(PromoFileError, match="give its day as both kickoff_from and kickoff_to"):
        promotion("king_of_the_court", stake=5, pool=1_000_000)


def test_the_figure_expected_averages_the_books_and_takes_each_once() -> None:
    first = lines(("Big Center", 46.5, -110, -110), ("Big Center", 30.5, -900, 600))
    one_sided = lines(("Big Center", 60.5, 900, None))
    slate = event(
        book("draftkings", first),
        book("fanduel", lines(("Big Center", 48.5, -110, -110))),
        book("betmgm", one_sided),
        sport=NBA,
    )

    # An even line is the figure itself, and a price on one side alone says nothing.
    assert expected_figures([slate]) == {("game-1", "Big Center"): pytest.approx(47.5)}


@pytest.mark.parametrize("first", ["draftkings", "fanduel"])
def test_a_player_two_books_spell_differently_is_one_player(first: str) -> None:
    books = [
        book("draftkings", lines(("Big Center Jr.", 46.5, 105, -135), GUARD)),
        book("fanduel", lines(("Big Center Jr", 46.5, -125, -105), GUARD)),
    ]
    books.sort(key=lambda each: each.book != first)
    slate = event(*books, sport=NBA, kickoff=TONIGHT)

    result = found(king(), [slate])

    # He is named as the promotion's book has him, and his bet there is valued with the prices
    # of both books. Valued on that book alone, its Under would be the one that costs least.
    assert sorted(each.player for each in result.contenders) == ["Big Center Jr.", "Star Guard"]
    assert result.unhedged is not None
    (leg,) = result.unhedged.legs
    assert (leg.outcome.description, leg.outcome.name) == ("Big Center Jr.", "Over")
    assert leg.chance.books == 2


def test_two_players_one_book_tells_apart_by_a_suffix_stay_two() -> None:
    family = (("Old Star", 44.5, -110, -110), ("Old Star Jr.", 20.5, -110, -110), GUARD)
    slate = event(
        book("draftkings", lines(*family)),
        book("fanduel", lines(*family)),
        sport=NBA,
        kickoff=TONIGHT,
    )

    result = found(king(), [slate])

    assert [each.player for each in result.contenders] == ["Old Star", "Star Guard"]
    assert "3 in Away Team at Home Team" in result.remarks[-1]


def test_the_play_is_the_cheapest_bet_that_qualifies() -> None:
    result = found(king(), SLATE)

    chances = lead_chances(list(expected_figures(SLATE).values()))
    names = [name for _, name in expected_figures(SLATE)]
    assert [each.player for each in result.contenders] == [
        name
        for chance, name in sorted(zip(chances, names, strict=True), reverse=True)
        if chance >= LOWEST_CHANCE
    ]
    assert "Bench Big" not in [each.player for each in result.contenders]
    assert result.unhedged is not None
    (leg,) = result.unhedged.legs
    bets = [each for each in result.contenders if each.leg is not None]
    assert leg == max(bets, key=lambda each: each.bet_value).leg
    # The reward is worth the same on any of them: the pool over the people who enter.
    reward = 1_000_000 / ENTRANTS * 0.7
    assert result.unhedged.expected_value == pytest.approx(
        reward + 5 * (leg.probability * leg.price - 1)
    )
    assert result.unhedged.stake == 5
    assert result.hedged is None
    assert result.no_hedge == optimizer.KING_NO_HEDGE


def test_more_people_entered_make_it_worth_less() -> None:
    few, many = found(king(entrants=40_000), SLATE), found(king(entrants=160_000), SLATE)

    assert few.unhedged is not None
    assert many.unhedged is not None
    assert few.unhedged.expected_value - many.unhedged.expected_value == pytest.approx(
        0.7 * (1_000_000 / 40_000 - 1_000_000 / 160_000)
    )


def test_a_player_with_no_bet_inside_the_limits_is_listed_without_one() -> None:
    short: Line = ("Big Center", 46.5, -260, -240)
    result = found(king(), [game(short, GUARD)])

    center = next(each for each in result.contenders if each.player == "Big Center")
    assert center.leg is None
    assert result.unhedged is not None
    assert result.unhedged.legs[0].outcome.description == "Star Guard"
    assert any(
        line.startswith("    Big Center: leads ")
        and line.endswith(
            "No points, rebounds and assists bet on him fits and can be valued, but another prop "
            "may fit."
        )
        for line in text(king(), [game(short, GUARD)])
    )


def test_no_bet_inside_the_limits_still_lists_who_could_lead() -> None:
    entry = king(min_odds=150)

    result = found(entry, SLATE)

    assert result.unhedged is None
    assert result.remarks[0] == optimizer.KING_NO_BET.format(book="DraftKings")
    assert result.contenders
    assert any("Big Center: leads" in line for line in text(entry, SLATE))


def test_a_player_only_the_other_book_prices_is_in_the_running() -> None:
    elsewhere = event(book("fanduel", lines(CENTER)), sport=NBA, kickoff=TONIGHT)

    result = found(king(), [elsewhere, SLATE[1]])

    center = next(each for each in result.contenders if each.player == "Big Center")
    assert center.leg is None
    assert not center.listed
    assert any(
        line.startswith("    Big Center: leads ")
        and line.endswith(
            "DraftKings has no points, rebounds and assists line on him yet, but another prop may "
            "fit."
        )
        for line in text(king(), [elsewhere, SLATE[1]])
    )


@pytest.mark.parametrize("theirs", [(), (BENCH,)])
def test_a_night_the_promotion_s_book_has_not_priced_yet_says_so(theirs: tuple[Line, ...]) -> None:
    """Its book has no line at all, or only on a player too unlikely to lead to be listed."""
    slate = event(
        book("fanduel", lines(CENTER, GUARD, BENCH)),
        book("draftkings", lines(*theirs)),
        sport=NBA,
        kickoff=TONIGHT,
    )

    result = found(king(), [slate])

    assert result.unhedged is None
    assert result.remarks[0] == (
        "DraftKings has no points, rebounds and assists line yet on any player likely enough to "
        "lead, so there is no bet to name. Read again nearer tip-off."
    )
    assert [each.player for each in result.contenders] == ["Big Center", "Star Guard"]


def test_a_bet_with_no_fair_chance_is_not_said_to_be_outside_the_limits() -> None:
    slate = event(
        book("fanduel", lines(("Big Center", 48.5, -110, -110))),
        book("draftkings", lines(("Big Center", 46.5, -110, None))),
        sport=NBA,
        kickoff=TONIGHT,
    )

    result = found(king(), [slate])

    assert result.unhedged is None
    assert result.contenders[0].listed
    assert "inside this promotion's limits and can be valued" in result.remarks[0]


EARLY = game(number=3, away_team="Early Birds", home_team="Night Owls")
TOO_HIGH = "With players missing, every chance of leading here is too high and every share too low."


def test_games_no_book_has_a_line_in_yet_are_named() -> None:
    one_sided = game(
        ("Lone Over", 50.5, -110, None), number=4, away_team="Tall Trees", home_team=None
    )

    result = found(king(), [*SLATE, EARLY, one_sided])

    assert result.remarks[:-1] == (
        optimizer.KING_ANY_PLAYER,
        "No book read has a points, rebounds and assists line with each side once yet for Early "
        "Birds at Night Owls, Tall Trees at home team. Read again nearer tip-off.",
        TOO_HIGH,
    )
    assert result.contenders == found(king(), SLATE).contenders


def test_a_game_priced_in_part_shows_how_few_players_are_counted() -> None:
    part = game(BENCH, number=3, away_team="Early Birds", home_team="Night Owls")

    result = found(king(), [SLATE[0], part])

    assert result.remarks == (
        optimizer.KING_ANY_PLAYER,
        "Players counted, by game: 2 in Away Team at Home Team, 1 in Early Birds at Night Owls. "
        "A game already over is not in the list of games read, so the tool cannot tell if one is "
        "missing. If one is, or if a game here has only a few players or lacks its star, every "
        "chance of leading here is too high and every share too low.",
    )


def test_games_already_under_way_are_said_to_be_left_out() -> None:
    under_way = game(CENTER, number=5, kickoff=NOW - timedelta(hours=1))
    another = game(number=6, kickoff=NOW - timedelta(minutes=5))
    yesterday = game(number=7, kickoff=NOW - timedelta(days=1))

    none = found(king(), SLATE)
    one = found(king(), [*SLATE, under_way, yesterday])
    two = found(king(), [*SLATE, under_way, another, EARLY])

    assert len(none.remarks) == 2
    assert one.remarks[1:3] == (
        "1 of that night's games has already started, so its players are not counted.",
        TOO_HIGH,
    )
    assert two.remarks[1] == (
        "2 of that night's games have already started, so their players are not counted."
    )
    assert "Early Birds at Night Owls" in two.remarks[2]
    assert two.remarks[3] == TOO_HIGH
    assert one.contenders == two.contenders == none.contenders


def test_a_night_under_way_with_no_lines_left_says_so() -> None:
    under_way = game(CENTER, number=5, kickoff=NOW - timedelta(hours=1))

    assert found(king(), [under_way]).remarks == (optimizer.KING_ALL_STARTED,)
    assert found(king(), [under_way, EARLY]).remarks == (
        optimizer.KING_NO_LINES,
        "1 of that night's games has already started, so its players are not counted.",
    )


NO_LONGER = "which may have been postponed or moved, so"
LOOK_AGAIN = (
    "The list of games is kept for an hour: to look again, read the prices after that, or with "
    "--refresh on the command line."
)


def gone(*event_ids: str) -> dict[str, list[AnyPromotion]]:
    """Games read for the King of the Court that the odds provider no longer had."""
    return {event_id: [king()] for event_id in event_ids}


def test_a_game_the_odds_provider_no_longer_has_is_named_and_its_players_left_out() -> None:
    another = game(number=4, away_team="Tall Trees", home_team="Low Hills")
    under_way = game(CENTER, number=5, kickoff=NOW - timedelta(hours=1))

    one = found(king(), [*SLATE, EARLY], gone=gone("game-3"))
    more = found(king(), [*SLATE, EARLY, another, under_way], gone=gone("game-3", "game-4"))

    # It has no line for another reason than that no book has one yet, and if it was put off to
    # another night the chances are not too high.
    assert one.remarks[1:3] == (
        f"The odds provider no longer has Early Birds at Night Owls, {NO_LONGER} its players are "
        f"not counted. {LOOK_AGAIN}",
        optimizer.KING_STILL_ON,
    )
    assert one.remarks[3].startswith("Players counted, by game: 2 in Away Team at Home Team, 2 in")
    assert "Early Birds" not in one.remarks[3]
    assert more.remarks[1:5] == (
        "1 of that night's games has already started, so its players are not counted.",
        TOO_HIGH,
        "The odds provider no longer has Early Birds at Night Owls and Tall Trees at Low Hills, "
        f"{NO_LONGER} their players are not counted. {LOOK_AGAIN}",
        optimizer.KING_STILL_ON,
    )
    assert one.contenders == more.contenders == found(king(), SLATE).contenders


def test_a_night_with_no_line_says_which_games_the_odds_provider_no_longer_has() -> None:
    under_way = game(CENTER, number=5, kickoff=NOW - timedelta(hours=1))
    started = "1 of that night's games has already started, so its players are not counted."
    none_left = (
        f"The odds provider no longer has Early Birds at Night Owls, {NO_LONGER} no player's "
        f"chance of leading that night can be worked out. {LOOK_AGAIN}"
    )

    assert found(king(), [EARLY], gone=gone("game-3")).remarks == (none_left,)
    # They have not all started, so it is not said that they have.
    assert found(king(), [EARLY, under_way], gone=gone("game-3")).remarks == (none_left, started)
    assert found(king(), [game(), EARLY, under_way], gone=gone("game-3")).remarks == (
        optimizer.KING_NO_LINES,
        started,
        f"The odds provider no longer has Early Birds at Night Owls, {NO_LONGER} its players are "
        f"not counted. {LOOK_AGAIN}",
    )


def over_twice(second: float, **overrides: Any) -> Event:
    """A game whose one line has its over there twice, and its under once."""
    line = at_two(lines(CENTER), "Over", second)
    return game(**overrides, books=(book("draftkings", line), book("fanduel", line)))


@pytest.mark.parametrize("second", [-112, 150])
def test_a_game_whose_lines_have_a_side_twice_is_named(second: float) -> None:
    twice = over_twice(second, number=3, away_team="Early Birds", home_team="Night Owls")

    result = found(king(), [*SLATE, twice])

    assert result.remarks[1:3] == (
        "No book read has a points, rebounds and assists line with each side once yet for Early "
        "Birds at Night Owls. Read again nearer tip-off.",
        TOO_HIGH,
    )


def test_what_a_night_with_no_lines_says() -> None:
    assert optimizer.KING_NO_LINES == (
        "No book read has a points, rebounds and assists line with each side once for that night "
        "yet, so no player's chance of leading it can be worked out. Books add them on the day. "
        "Once the last game has started, it is too late to bet."
    )


@pytest.mark.parametrize(
    "slate",
    [
        [],
        [game()],
        [game(("Big Center", 46.5, -110, None))],
        [over_twice(-112)],
        [over_twice(150)],
    ],
)
def test_a_night_with_no_lines_yet_says_so(slate: list[Event]) -> None:
    result = found(king(), slate)

    assert result.unhedged is None
    assert result.remarks == (optimizer.KING_NO_LINES,)
    assert KING_NOTE not in text(king(), slate)


def test_a_market_not_on_the_pennsylvania_list_is_not_valued() -> None:
    listed = PaMarkets(frozenset({("draftkings", NBA, "h2h")}))

    result = found(king(), SLATE, offered=listed)

    assert result.unhedged is None
    assert "None of its markets is on" in result.remarks[0]


def test_the_report_says_what_it_is_and_who_could_lead() -> None:
    shown = text(king(name="Tuesday king"), SLATE)

    assert shown[2] == (
        "Tuesday king: DraftKings King of the Court: bet $5.00 on an NBA player, get a share of "
        "$1,000,000.00 in bonus bets (counted at 70% of face value) if he has the night's most "
        "points, rebounds and assists"
    )
    # Its one market and its sport are its kind's own, so neither is listed as a limit.
    assert "markets:" not in shown[4]
    assert "sport:" not in shown[4]
    start = shown.index(
        "  Who could lead the night, if 80,000 people enter and back each player as often as he "
        "leads:"
    )
    assert shown[start + 1].startswith("    Big Center: leads ")
    assert "for a share of about $" in shown[start + 1]
    assert "Cheapest bet: " in shown[start + 1]
    assert shown[start + 1].endswith(" on average.")
    assert "  Players under 2.5% are left out: how many people back one is not known." in shown
    assert shown[-1] == KING_NOTE
    assert "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0" in KING_NOTE


def test_a_bet_better_than_fair_says_it_makes_money() -> None:
    generous = event(
        book("draftkings", lines(("Big Center", 46.5, 130, -160))),
        *(book(key, lines(("Big Center", 46.5, -110, -110))) for key in ("fanduel", "betmgm")),
        sport=NBA,
        kickoff=TONIGHT,
    )

    (line,) = [each for each in text(king(), [generous]) if "Big Center: leads" in each]

    assert "Cheapest bet: Over 46.5 +130, which makes $" in line


def test_a_line_on_a_whole_number_says_a_push_earns_nothing_extra() -> None:
    result = found(king(), [game(("Big Center", 46, -110, -110))])

    assert optimizer.PUSH in result.remarks


def test_its_bet_is_logged_as_an_ordinary_one() -> None:
    (play,) = plays(found(king(name="Tuesday king"), SLATE))

    logged = play.logged_as()
    assert (logged["market"], logged["stake"], logged["bonus_bet"]) == (
        POINTS_REBOUNDS_ASSISTS,
        5,
        False,
    )
    assert logged["notes"] == "Tuesday king"
    assert play.says()[1] == ("It is logged as an ordinary bet: the log does not hold the reward.")


def test_it_sits_beside_a_promotion_on_the_same_games() -> None:
    priced = event(
        book("draftkings", lines(CENTER), moneyline(-150, 130)),
        book("fanduel", lines(CENTER), moneyline(-145, 125)),
        sport=NBA,
        kickoff=TONIGHT,
    )
    bonus = promotion("bonus_bet", amount=25, sport=NBA, markets=["h2h"])

    first, second = recommend([king(), bonus], {NBA: [priced]}, NOW)

    assert first.contenders
    assert second.contenders == ()
    assert second.unhedged is not None


def test_a_day_is_enough_for_its_window() -> None:
    day = date(2026, 12, 15)
    (entry,) = parse_promotions(
        f'[[promotion]]\nname = "A"\nbook = "draftkings"\nkind = "king_of_the_court"\nstake = 5\n'
        f"pool = 5000000\nkickoff_from = {day}\nkickoff_to = {day}\n"
    )

    assert entry.kickoff_from is not None
    assert entry.kickoff_to is not None
    assert entry.kickoff_to - entry.kickoff_from < timedelta(days=1)
