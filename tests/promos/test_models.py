import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from sportstools.odds.models import Event
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.models import (
    KINDS,
    BetAndGet,
    BonusBet,
    BoostedPrice,
    DepositMatch,
    EarlyWin,
    KingOfTheCourt,
    NoSweat,
    ParlayBoost,
    ParlayInsurance,
    ProfitBoost,
    PromoFileError,
    load_promotions,
    parse_promotions,
    validate_promotion,
)
from tests.promos.builders import event, promotion

EASTERN = ZoneInfo("America/New_York")
EXAMPLE = Path(__file__).parents[2] / "promos.example.toml"


def test_the_example_file_shows_every_kind() -> None:
    promotions = load_promotions(EXAMPLE)

    assert [type(entry) for entry in promotions] == [
        BonusBet,
        BonusBet,
        ProfitBoost,
        ProfitBoost,
        ProfitBoost,
        ProfitBoost,
        NoSweat,
        DepositMatch,
        BetAndGet,
        BetAndGet,
        ParlayBoost,
        ParlayBoost,
        BoostedPrice,
        ParlayBoost,
        ParlayBoost,
        ParlayBoost,
        ParlayInsurance,
        EarlyWin,
        KingOfTheCourt,
    ]
    # The examples are made up, and none of them lapses while the file is being read.
    assert all(entry.name.startswith("Example") for entry in promotions)
    assert all(entry.active(datetime.now(UTC)) for entry in promotions)
    assert [entry.name for entry in promotions if entry.futures] == ["Example futures boost"]


def test_a_promotion_with_only_what_it_needs() -> None:
    entry = promotion("bonus_bet", amount=25)

    assert isinstance(entry, BonusBet)
    assert entry.amount == 25.0
    assert entry.book == "fanduel"
    assert entry.hedge_book == "draftkings"
    assert entry.expires is None
    assert entry.active(datetime.now(UTC))
    assert entry.sport == NFL
    assert entry.markets == ("h2h", "spreads", "totals")
    assert entry.terms == ""
    assert entry.min_price is None
    assert entry.max_price is None
    assert entry.accepts(1.01)
    assert entry.accepts(50.0)
    assert promotion("bonus_bet", amount=25, book="draftkings").hedge_book == "fanduel"
    assert promotion("bonus_bet", amount=25, book="betmgm").hedge_book is None


def test_a_date_expires_at_the_end_of_that_day_in_eastern_time() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20\n"
    )

    end = datetime(2026, 12, 20, 23, 59, 59, tzinfo=EASTERN)
    assert entry.expires == end
    assert entry.active(end)
    assert not entry.active(end + timedelta(seconds=1))


def test_a_time_without_a_zone_is_eastern_time() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20T19:00:00\n"
    )

    assert entry.expires == datetime(2026, 12, 20, 19, 0, tzinfo=EASTERN)


def test_a_time_with_a_zone_is_kept() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20T19:00:00-08:00\n"
    )

    assert entry.expires == datetime(2026, 12, 21, 3, 0, tzinfo=UTC)


BONUS = '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'


def test_a_kickoff_window_given_in_days_runs_from_the_first_to_the_end_of_the_last() -> None:
    (entry,) = parse_promotions(BONUS + "kickoff_from = 2026-12-11\nkickoff_to = 2026-12-12\n")

    first = datetime(2026, 12, 11, tzinfo=EASTERN)
    last = datetime(2026, 12, 12, 23, 59, 59, tzinfo=EASTERN)
    assert (entry.kickoff_from, entry.kickoff_to) == (first, last)
    assert entry.covers(first)
    assert entry.covers(last)
    assert not entry.covers(first - timedelta(seconds=1))
    assert not entry.covers(last + timedelta(seconds=1))


def test_a_kickoff_window_takes_a_time_and_either_end_alone() -> None:
    (late,) = parse_promotions(BONUS + "kickoff_to = 2026-12-13T03:00:00\n")
    (early,) = parse_promotions(BONUS + "kickoff_from = 2026-12-19T12:00:00-08:00\n")
    (anything,) = parse_promotions(BONUS)

    assert late.kickoff_to == datetime(2026, 12, 13, 3, 0, tzinfo=EASTERN)
    assert late.covers(datetime(2026, 12, 13, 2, 30, tzinfo=EASTERN))
    assert not late.covers(datetime(2026, 12, 13, 3, 30, tzinfo=EASTERN))
    assert early.kickoff_from == datetime(2026, 12, 19, 20, 0, tzinfo=UTC)
    assert not early.covers(datetime(2026, 12, 19, 19, 0, tzinfo=UTC))
    assert anything.covers(datetime(2030, 1, 1, tzinfo=UTC))


def test_a_kickoff_window_that_ends_before_it_starts_is_a_problem() -> None:
    with pytest.raises(PromoFileError, match="kickoff_from is after kickoff_to"):
        parse_promotions(BONUS + "kickoff_from = 2026-12-13\nkickoff_to = 2026-12-12\n")


def test_a_kickoff_that_is_not_a_day_or_a_time_is_a_problem() -> None:
    with pytest.raises(PromoFileError, match="kickoff_from"):
        parse_promotions(BONUS + 'kickoff_from = "this weekend"\n')


BOOSTED = (
    '[[promotion]]\nname = "A"\nbook = "draftkings"\nkind = "boosted_price"\nodds = 130\n'
    'max_stake = 25\ngames = ["Home"]\nmarket = "player_points"\npick = "Over"\n'
    "expires = 2026-12-20\n"
)


def test_a_boosted_price_names_its_bet() -> None:
    (plain,) = parse_promotions(BOOSTED + 'point = 29.5\nplayer = "Made-up Player"\n')
    (two,) = parse_promotions(
        BOOSTED.replace('market = "player_points"', 'market = ["player_points", "alternate"]')
    )

    assert isinstance(plain, BoostedPrice)
    assert plain.price == pytest.approx(2.3)
    assert (plain.pick, plain.point, plain.player) == ("Over", 29.5, "Made-up Player")
    assert plain.market_keys == ("player_points",)
    assert two.market_keys == ("player_points", "alternate")
    assert (two.point, two.player) == (None, None)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('games = ["Home"]\n', ""), "a boosted price needs its game"),
        (('market = "player_points"', "market = []"), "a market needs a name"),
        (('market = "player_points"', 'market = ["a", "a"]'), "a market is named twice"),
        (("odds = 130", "odds = 50"), "odds"),
        (("odds = 130", 'odds = 130\nsport = ["a", "b"]'), "so it names one sport"),
        (("expires = 2026-12-20\n", ""), "needs the day of its game: kickoff_to"),
        (('pick = "Over"', 'pick = ""'), "pick"),
        (('pick = "Over"', 'pick = " "'), "pick: it cannot be blank"),
        (('pick = "Over"', 'pick = "Over"\nplayer = ""'), "player: it cannot be blank"),
        (('pick = "Over"', 'pick = "Over"\nplayer = " "'), "player: it cannot be blank"),
    ],
)
def test_a_boosted_price_that_does_not_say_enough_is_a_problem(
    change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(PromoFileError, match=problem):
        parse_promotions(BOOSTED.replace(*change))


def test_a_boosted_price_is_on_the_first_of_its_team_s_games() -> None:
    (entry,) = parse_promotions(BOOSTED)
    (later,) = parse_promotions(BOOSTED + "kickoff_from = 2026-12-14\n")
    assert isinstance(entry, BoostedPrice)
    assert isinstance(later, BoostedPrice)
    friday = datetime(2026, 12, 11, 20, 0, tzinfo=EASTERN)

    def game(event_id: str, days: int, home: str = "Home Team") -> Event:
        kickoff = friday + timedelta(days=days)
        return Event(event_id, "basketball_nba", kickoff, home, "Away Team", friday)

    listed = [game("third", 4), game("first", 0), game("other", 0, "Elsewhere"), game("second", 2)]

    first = entry.its_game(listed)
    assert first == listed[1]
    # A game in play is still the bet's game: the bet does not pass to the next one.
    assert first is not None
    assert first.started(friday + timedelta(hours=1))
    assert later.its_game(listed) == listed[0]
    assert entry.its_game([listed[2]]) is None
    assert entry.its_game([]) is None


def test_a_boosted_price_with_its_expiry_alone_is_kept_in_the_file_but_not_added() -> None:
    (kept, bonus) = parse_promotions(BOOSTED + BONUS)
    settings = {
        "name": "A",
        "book": "draftkings",
        "kind": "boosted_price",
        "odds": 130,
        "max_stake": 25,
        "games": ["Home"],
        "market": "player_points",
        "pick": "Over",
        "expires": datetime(2026, 12, 20, 20, 0, tzinfo=EASTERN),
    }

    # The rest of the file is still read. The report asks for the day.
    assert isinstance(kept, BoostedPrice)
    assert not kept.dated
    assert bonus.kind == "bonus_bet"
    with pytest.raises(ValidationError, match="needs the day of its game: kickoff_to"):
        validate_promotion(settings)
    added = validate_promotion(settings | {"kickoff_to": datetime(2026, 12, 20, tzinfo=EASTERN)})
    assert isinstance(added, BoostedPrice)
    assert added.dated


def test_the_day_of_its_game_is_enough_without_an_expiry() -> None:
    (entry,) = parse_promotions(BOOSTED.replace("expires = 2026-12-20", "kickoff_to = 2026-12-13"))

    assert isinstance(entry, BoostedPrice)
    assert entry.expires is None


def test_a_promotion_is_over_once_its_last_game_may_no_longer_kick_off() -> None:
    (entry,) = parse_promotions(BOOSTED.replace("expires = 2026-12-20", "kickoff_to = 2026-12-13"))
    (later,) = parse_promotions(BOOSTED + "kickoff_to = 2026-12-13\n")

    end = datetime(2026, 12, 13, 23, 59, 59, tzinfo=EASTERN)
    assert entry.active(end)
    assert not entry.active(end + timedelta(seconds=1))
    # Without games left to bet on, a later expiry does not keep it going.
    assert later.expires == datetime(2026, 12, 20, 23, 59, 59, tzinfo=EASTERN)
    assert not later.active(end + timedelta(seconds=1))


def test_a_promotion_says_which_games_are_its_own() -> None:
    (entry,) = parse_promotions(BONUS + 'games = ["home"]\nkickoff_to = 2026-12-13\n')
    (any_game,) = parse_promotions(BONUS)
    sunday = datetime(2026, 12, 13, 13, 0, tzinfo=EASTERN)

    def game(home: str | None, kickoff: datetime = sunday) -> Event:
        return Event("game", "americanfootball_nfl", kickoff, home, "Away Team", sunday)

    assert entry.names(game("Home Team"))
    assert not entry.names(game("Other Team"))
    assert not entry.names(game("Home Team", sunday + timedelta(days=1)))
    assert any_game.names(game(None))


@pytest.mark.parametrize("typed", ["Union Sao", "union sao", "Sao"])
def test_a_boosted_price_is_on_the_team_as_typed_before_one_that_differs_by_an_accent(
    typed: str,
) -> None:
    (entry,) = parse_promotions(BOOSTED.replace("Home", typed))
    assert isinstance(entry, BoostedPrice)
    assert entry.games == (typed,)
    friday = datetime(2026, 12, 11, 20, 0, tzinfo=EASTERN)
    accented = event(event_id="accented", home_team="Union São Example", kickoff=friday)
    saturday = friday + timedelta(days=1)
    written = event(event_id="written", home_team="Union Sao", kickoff=saturday)

    assert entry.its_game([accented, written]) == written
    # With no such team listed, it is the one typed without its accent.
    assert entry.its_game([accented]) == accented


@pytest.mark.parametrize("typed", ["Example", "St Sample"])
def test_a_boosted_price_is_on_the_team_of_that_whole_name(typed: str) -> None:
    (entry,) = parse_promotions(BOOSTED.replace("Home", typed))
    assert isinstance(entry, BoostedPrice)
    friday = datetime(2026, 12, 11, 20, 0, tzinfo=EASTERN)
    longer = event(
        event_id="longer", home_team="Example Town", away_team="St. Sample City", kickoff=friday
    )
    whole = event(
        event_id="whole",
        home_team="Example",
        away_team="St. Sample",
        kickoff=friday + timedelta(days=1),
    )

    assert entry.its_game([longer, whole]) == whole
    assert entry.its_game([longer]) == longer


def test_a_boosted_price_is_on_the_game_with_both_of_its_teams() -> None:
    (entry,) = parse_promotions(BOOSTED.replace('"Home"', '"St Sample", "Birds"'))
    assert isinstance(entry, BoostedPrice)
    both = event(event_id="both", home_team="St. Sample", away_team="Example Seabirds")
    # "Birds" is nearer to this team's name, but the other one named is not in the game.
    one = event(event_id="one", home_team="Red Birds", away_team="Nobody")

    assert entry.its_game([one, both]) == both


def test_a_boosted_price_finds_its_game_by_the_end_of_one_team_and_the_start_of_the_other() -> None:
    (entry,) = parse_promotions(BOOSTED.replace("Home", "Town Sample"))
    assert isinstance(entry, BoostedPrice)
    game = event(away_team="Example Town", home_team="Sample City")

    assert entry.its_game([event(event_id="other"), game]) == game


def test_a_promotion_names_its_teams_without_their_accents() -> None:
    entry = promotion("bonus_bet", amount=10, games=["Sao"])

    assert entry.names(event(home_team="São Example"))
    assert not entry.names(event(home_team="Example"))


def test_a_promotion_takes_every_game_a_team_s_name_fits() -> None:
    entry = promotion("bonus_bet", amount=10, games=["Example", "St Sample"])

    assert entry.names(event(home_team="Example"))
    assert entry.names(event(home_team="Example Town"))
    assert entry.names(event(home_team="St. Sample"))
    assert not entry.names(event(home_team="West Sample"))


def test_a_promotion_on_a_team_with_a_mark_in_its_name_takes_no_other_team_s_game() -> None:
    entry = promotion("bonus_bet", amount=10, games=["A&M"])

    assert entry.names(event(home_team="Sample A&M"))
    assert not entry.names(event(home_team="American Example"))


def test_a_promotion_can_cover_more_than_one_sport() -> None:
    (one,) = parse_promotions(BONUS)
    (named,) = parse_promotions(BONUS + 'sport = "icehockey_nhl"\n')
    (both,) = parse_promotions(BONUS + 'sport = ["mma_mixed_martial_arts", "boxing_boxing"]\n')

    assert one.sports == ("americanfootball_nfl",)
    assert named.sports == ("icehockey_nhl",)
    assert both.sports == ("mma_mixed_martial_arts", "boxing_boxing")


@pytest.mark.parametrize(
    ("setting", "problem"),
    [
        ("sport = []", "a sport needs a name"),
        ('sport = ["boxing_boxing", " "]', "a sport needs a name"),
        ('sport = ""', "a sport needs a name"),
        ('sport = ["boxing_boxing", "boxing_boxing"]', "a sport is named twice"),
    ],
)
def test_a_sport_needs_a_name_and_is_named_once(setting: str, problem: str) -> None:
    with pytest.raises(PromoFileError, match=problem):
        parse_promotions(BONUS + setting + "\n")


@pytest.mark.parametrize("games", [[""], ["  "], ["Example", ""]])
def test_a_blank_team_is_refused_whatever_the_kind(games: list[str]) -> None:
    # A blank is in every team's name, so it would take every game.
    entries = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))["promotion"]
    assert {entry["kind"] for entry in entries} == set(KINDS)

    for entry in entries:
        with pytest.raises(ValidationError) as refused:
            validate_promotion(entry | {"games": games})

        (problem,) = refused.value.errors()
        assert problem["loc"] == (entry["kind"], "games")
        assert problem["msg"] == (
            "Value error, a team needs a name, or a part of one: take out any blank"
        )


def test_odds_limits_are_american_odds() -> None:
    entry = promotion("bonus_bet", amount=25, min_odds=-200, max_odds=400)

    assert entry.min_price == 1.5
    assert entry.max_price == 5.0
    assert not entry.accepts(1.49)
    assert entry.accepts(1.5)
    assert entry.accepts(5.0)
    assert not entry.accepts(5.01)


def test_markets_are_put_in_order() -> None:
    entry = promotion("bonus_bet", amount=25, markets=["totals", "h2h", "totals"])

    assert entry.markets == ("h2h", "totals")


def test_a_profit_boost_can_name_player_prop_markets() -> None:
    entry = promotion(
        "profit_boost",
        boost=50,
        max_stake=25,
        markets=["player_pass_yds_alternate", "spreads", "player_pass_yds", "spreads"],
    )

    assert isinstance(entry, ProfitBoost)
    assert entry.markets == ("player_pass_yds", "player_pass_yds_alternate", "spreads")
    assert entry.prop_markets == ("player_pass_yds", "player_pass_yds_alternate")
    assert entry.main_markets == ("spreads",)
    # The usual three are main markets, with no props to read.
    plain = promotion("profit_boost", boost=50, max_stake=25)
    assert isinstance(plain, ProfitBoost)
    assert plain.prop_markets == ()
    assert plain.main_markets == ("h2h", "spreads", "totals")
    # A futures market is read for the whole competition at once, so it is no prop.
    futures = promotion(
        "profit_boost",
        boost=50,
        max_stake=25,
        sport="americanfootball_nfl_super_bowl_winner",
        markets=["outrights"],
    )
    assert isinstance(futures, ProfitBoost)
    assert (futures.prop_markets, futures.main_markets) == ((), ("outrights",))


def test_a_profit_boost_reads_a_game_s_alternate_lines_one_game_at_a_time() -> None:
    entry = promotion(
        "profit_boost",
        boost=30,
        max_stake=25,
        markets=["totals", "alternate_totals", "spreads", "alternate_spreads"],
    )

    assert isinstance(entry, ProfitBoost)
    assert entry.prop_markets == ("alternate_spreads", "alternate_totals")
    assert entry.main_markets == ("spreads", "totals")


@pytest.mark.parametrize(
    ("kind", "size"), [("bonus_bet", {"amount": 25}), ("no_sweat", {"max_stake": 25})]
)
def test_a_bet_worth_most_at_long_odds_takes_alternate_lines_but_no_props(
    kind: str, size: dict[str, int]
) -> None:
    entry = promotion(kind, **size, markets=["totals", "alternate_totals", "alternate_spreads"])

    assert entry.prop_markets == ("alternate_spreads", "alternate_totals")
    assert entry.main_markets == ("totals",)
    # Each costs a credit a game, so a promotion that names no market reads none of them.
    assert promotion(kind, **size).markets == ("h2h", "spreads", "totals")
    with pytest.raises(PromoFileError, match="only these markets are priced so far"):
        promotion(kind, **size, markets=["player_pass_yds"])
    with pytest.raises(PromoFileError, match="a futures market is a competition's alone"):
        promotion(kind, **size, markets=["outrights", "alternate_totals"])


@pytest.mark.parametrize(
    ("kind", "settings"),
    [
        ("deposit_match", {"amount": 100, "playthrough": 5}),
        ("bet_and_get", {"stake": 5, "bonus": 50}),
        ("parlay_insurance", {"legs": 4, "max_stake": 25}),
    ],
)
def test_every_other_kind_is_held_to_the_main_markets(kind: str, settings: dict[str, int]) -> None:
    with pytest.raises(PromoFileError, match="priced so far: h2h, outrights, spreads, totals"):
        promotion(kind, **settings, markets=["alternate_totals"])


def test_a_no_sweat_refund_in_bonus_bets_is_discounted() -> None:
    bonus = promotion("no_sweat", max_stake=100)
    cash = promotion("no_sweat", max_stake=100, refund_as="cash", refund=50)
    own = promotion("no_sweat", max_stake=100, bonus_bet_value=60, refund=50)

    assert isinstance(bonus, NoSweat)
    assert isinstance(cash, NoSweat)
    assert isinstance(own, NoSweat)
    assert bonus.refund_value == pytest.approx(0.7)
    assert cash.refund_value == pytest.approx(0.5)
    assert own.refund_value == pytest.approx(0.3)


def test_a_deposit_match_gives_its_wagering_either_way() -> None:
    multiple = promotion("deposit_match", amount=100, playthrough=10)
    dollars = promotion("deposit_match", amount=100, wagering=750)

    assert isinstance(multiple, DepositMatch)
    assert isinstance(dollars, DepositMatch)
    assert multiple.required_wagering == 1000.0
    assert dollars.required_wagering == 750.0


def test_a_bet_and_get_counts_its_bonus_bets_at_a_discount() -> None:
    entry = promotion("bet_and_get", stake=5, bonus=150)

    assert isinstance(entry, BetAndGet)
    assert entry.bonus_value == pytest.approx(105.0)
    assert not entry.requires_win


def test_a_bet_and_get_whose_reward_is_not_a_bonus_bet_is_counted_at_your_own_value() -> None:
    entry = promotion(
        "bet_and_get", stake=50, reward="a month of a streaming service", reward_value=8
    )

    assert isinstance(entry, BetAndGet)
    assert entry.reward == "a month of a streaming service"
    # Not 70% of anything: the owner's own figure, whole.
    assert entry.bonus_value == 8.0
    assert entry.bonus is None
    assert not entry.over_several_bets


def test_a_bet_and_get_can_be_wagered_over_several_bets() -> None:
    entry = promotion("bet_and_get", stake=100, bonus=25, over_several_bets=True)

    assert isinstance(entry, BetAndGet)
    assert entry.over_several_bets


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({}, "give bonus, the bonus bets it earns, or reward and reward_value"),
        (
            {"bonus": 25, "reward": "a subscription", "reward_value": 8},
            "reward and reward_value take the place of bonus",
        ),
        ({"reward": "a subscription"}, "give reward_value: what the reward is worth to you"),
        ({"reward_value": 8}, "reward_value needs the reward it is for"),
        ({"reward": " ", "reward_value": 8}, "say what the reward is"),
        ({"reward": "a subscription", "reward_value": 0}, "reward_value"),
        (
            {"reward": "a subscription", "reward_value": 8, "bonus_bet_value": 70},
            "bonus_bet_value is for bonus bets",
        ),
        (
            {"bonus": 25, "requires_win": True, "over_several_bets": True},
            "requires_win is for one qualifying bet",
        ),
    ],
)
def test_a_bet_and_get_that_does_not_say_what_it_pays_is_a_problem(
    settings: dict[str, object], problem: str
) -> None:
    with pytest.raises(PromoFileError, match=problem):
        promotion("bet_and_get", stake=50, **settings)


def test_parlays() -> None:
    boost = promotion("parlay_boost", boost=25, legs=3, max_stake=25, min_leg_odds=-300)
    insurance = promotion("parlay_insurance", legs=4, max_stake=25)

    assert isinstance(boost, ParlayBoost)
    assert isinstance(insurance, ParlayInsurance)
    assert boost.min_leg_price == pytest.approx(4 / 3)
    assert insurance.min_leg_price is None
    assert insurance.refund_value == pytest.approx(0.7)


def test_a_parlay_boost_that_grows_with_the_legs() -> None:
    entry = promotion("parlay_boost", boost_by_legs={4: 20, 2: 5, 3: 10}, max_stake=10)

    assert isinstance(entry, ParlayBoost)
    assert entry.grows
    # The schedule is kept fewest legs first, however it was typed.
    assert entry.schedule == ((2, 5.0), (3, 10.0), (4, 20.0))
    assert entry.boost_for(2) == 5.0
    assert entry.boost_for(4) == 20.0
    # The largest number given counts for any parlay longer than it.
    assert entry.boost_for(7) == 20.0
    assert entry.boost_for(1) is None
    assert entry.boost is None
    assert entry.legs is None


def test_a_parlay_boost_for_one_number_of_legs() -> None:
    entry = promotion("parlay_boost", boost=25, legs=3, max_stake=25)

    assert isinstance(entry, ParlayBoost)
    assert not entry.grows
    assert entry.schedule == ((3, 25.0),)
    assert entry.boost_for(3) == 25.0
    # It is for that number of legs alone.
    assert entry.boost_for(4) is None
    assert entry.boost_for(2) is None


def test_a_parlay_boost_for_a_number_of_legs_or_more() -> None:
    entry = promotion("parlay_boost", boost=25, min_legs=3, max_stake=10)

    assert isinstance(entry, ParlayBoost)
    assert not entry.grows
    assert entry.open_ended
    # It is tried at that many legs and the next two.
    assert entry.schedule == ((3, 25.0), (4, 25.0), (5, 25.0))
    assert entry.boost_for(2) is None
    assert entry.boost_for(3) == 25.0
    # Any longer parlay earns it too.
    assert entry.boost_for(9) == 25.0


def test_a_parlay_boost_takes_any_parlay_unless_told() -> None:
    entry = promotion("parlay_boost", boost=25, legs=3, max_stake=10)
    same_game = promotion(
        "parlay_boost", boost=30, min_legs=3, max_stake=10, parlay_type="same_game"
    )

    assert isinstance(entry, ParlayBoost)
    assert isinstance(same_game, ParlayBoost)
    assert entry.parlay_type == "any"
    assert same_game.parlay_type == "same_game"


def test_a_parlays_odds_limits_are_its_whole_price() -> None:
    entry = promotion("parlay_boost", boost=25, min_legs=3, max_stake=10, min_odds=300)

    assert isinstance(entry, ParlayBoost)
    assert entry.accepts(4.0)
    assert not entry.accepts(3.9)


def test_a_profit_boost_can_take_parlays() -> None:
    entry = promotion(
        "profit_boost",
        boost=25,
        max_stake=10,
        max_extra=40,
        min_odds=-200,
        parlays=True,
        parlay_type="across_games",
        games=["Chiefs", "Bills"],
    )

    assert isinstance(entry, ProfitBoost)
    parlay = entry.as_parlay()
    assert parlay.name == entry.name
    assert parlay.boost == 25.0
    # Two legs or more, at the same boost, held to the same whole price and stake.
    assert parlay.min_legs == 2
    assert parlay.boost_for(6) == 25.0
    assert parlay.min_odds == -200.0
    assert parlay.max_stake == 10.0
    assert parlay.max_extra == 40.0
    assert parlay.games == ("Chiefs", "Bills")
    assert parlay.parlay_type == "across_games"


def test_a_profit_boost_takes_no_parlays_unless_told() -> None:
    entry = promotion("profit_boost", boost=25, max_stake=10)

    assert isinstance(entry, ProfitBoost)
    assert not entry.parlays
    with pytest.raises(ValueError, match="takes no parlays"):
        entry.as_parlay()


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"parlay_type": "same_game"}, "parlay_type is for a boost that takes parlays"),
        ({"sgp_plus": True}, "sgp_plus is for a boost that takes parlays: add parlays = true"),
        (
            {"parlays": True, "sgp_plus": True, "parlay_type": "across_games"},
            "an SGP+ or SGPx holds a same-game parlay",
        ),
        (
            {
                "parlays": True,
                "sport": "americanfootball_nfl_super_bowl_winner",
                "markets": ["outrights"],
            },
            "a futures bet is one outcome: leave out parlays",
        ),
    ],
)
def test_a_profit_boost_with_parlays_is_checked(settings: dict[str, object], problem: str) -> None:
    with pytest.raises(PromoFileError) as error:
        promotion("profit_boost", boost=25, max_stake=10, **settings)

    assert problem in str(error.value)


def test_a_schedule_with_gaps_boosts_only_the_numbers_it_gives() -> None:
    entry = promotion("parlay_boost", boost_by_legs={2: 5, 4: 20}, max_stake=10)

    assert isinstance(entry, ParlayBoost)
    assert entry.boost_for(3) is None
    assert entry.boost_for(5) == 20.0


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        (
            {"boost": 5, "legs": 2, "boost_by_legs": {2: 5}},
            "boost_by_legs takes the place of boost, legs and min_legs: give one or the other",
        ),
        (
            {"boost_by_legs": {2: 5}, "min_legs": 2},
            "boost_by_legs takes the place of boost, legs and min_legs",
        ),
        ({"boost": 5, "legs": 3, "min_legs": 3}, "legs is that many legs exactly and min_legs"),
        (
            {"boost": 5, "boost_by_legs": {2: 5}},
            "boost_by_legs takes the place of boost, legs and min_legs",
        ),
        (
            {"legs": 2, "boost_by_legs": {2: 5}},
            "boost_by_legs takes the place of boost, legs and min_legs",
        ),
        ({"boost": 5}, "give boost with legs or min_legs, or boost_by_legs"),
        ({"legs": 3}, "give boost with legs or min_legs, or boost_by_legs"),
        ({}, "give boost with legs or min_legs, or boost_by_legs"),
        ({"min_legs": 3}, "give boost with legs or min_legs, or boost_by_legs"),
        ({"boost": 5, "min_legs": 1}, "min_legs: Input should be greater than or equal to 2"),
        ({"boost": 5, "legs": 3, "parlay_type": "sgp"}, "parlay_type: Input should be 'any'"),
        (
            {"boost": 5, "legs": 3, "sgp_plus": True, "parlay_type": "across_games"},
            "an SGP+ or SGPx holds a same-game parlay",
        ),
        ({"boost_by_legs": {}}, "boost_by_legs: give a boost for at least one number of legs"),
        ({"boost_by_legs": {1: 5}}, "boost_by_legs.1.[key]: Input should be greater than or equal"),
        ({"boost_by_legs": {2: 0}}, "boost_by_legs.2: Input should be greater than 0"),
    ],
)
def test_a_parlay_boost_gives_one_boost_or_a_schedule(
    settings: dict[str, object], problem: str
) -> None:
    with pytest.raises(PromoFileError) as error:
        promotion("parlay_boost", max_stake=10, **settings)

    assert problem in str(error.value)


def test_a_profit_boost() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=50)

    assert isinstance(entry, ProfitBoost)
    assert entry.boost == 30.0
    assert entry.max_extra is None


def test_an_empty_file_has_no_promotions() -> None:
    assert parse_promotions("") == []
    assert parse_promotions("# Nothing yet\n") == []


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"kind": "bonus_bet"}, "promotion 1 (Test promotion): amount: Field required"),
        ({"kind": "bonus_bet", "amount": 0}, "amount: Input should be greater than 0"),
        ({"kind": "bonus_bet", "amount": 5, "stake": 5}, "stake: Extra inputs are not permitted"),
        ({"kind": "free_money", "amount": 5}, "promotion 1 (Test promotion): "),
        ({"kind": "bonus_bet", "amount": 5, "book": "betrivers"}, "book: Input should be"),
        # The bet log takes Fanatics, and nothing can be worked out there without its prices.
        ({"kind": "bonus_bet", "amount": 5, "book": "fanatics"}, "book: Input should be"),
        ({"kind": "bonus_bet", "amount": 5, "min_odds": -50}, "min_odds: American odds"),
        ({"kind": "bonus_bet", "amount": 5, "max_odds": 99}, "max_odds: American odds"),
        (
            {"kind": "bonus_bet", "amount": 5, "min_odds": 300, "max_odds": 100},
            "min_odds is longer than max_odds",
        ),
        (
            {"kind": "bonus_bet", "amount": 5, "markets": ["player_pass_yds"]},
            (
                "markets: only these markets are priced so far: alternate_spreads, "
                "alternate_totals, h2h, outrights, spreads, totals"
            ),
        ),
        ({"kind": "bonus_bet", "amount": 5, "markets": []}, "markets: only these markets"),
        (
            {"kind": "profit_boost", "boost": 30, "max_stake": 10, "markets": []},
            "markets: a market needs a name",
        ),
        (
            {"kind": "profit_boost", "boost": 30, "max_stake": 10, "markets": ["h2h", " "]},
            "markets: a market needs a name",
        ),
        (
            {
                "kind": "profit_boost",
                "boost": 30,
                "max_stake": 10,
                "markets": ["outrights", "player_pass_yds"],
            },
            "markets: a futures market is a competition's alone",
        ),
        ({"kind": "bonus_bet", "amount": 5, "expires": "soon"}, "expires: "),
        ({"kind": "no_sweat", "max_stake": 50, "refund": 120}, "refund: Input should be less"),
        ({"kind": "no_sweat", "max_stake": 50, "refund_as": "points"}, "refund_as: "),
        ({"kind": "deposit_match", "amount": 100}, "give either wagering or playthrough"),
        (
            {"kind": "deposit_match", "amount": 100, "wagering": 500, "playthrough": 5},
            "give either wagering or playthrough",
        ),
        ({"kind": "parlay_boost", "boost": 25, "legs": 1, "max_stake": 5}, "legs: Input should"),
        (
            {"kind": "parlay_insurance", "legs": 3, "max_stake": 5, "min_leg_odds": 10},
            "min_leg_odds: American odds",
        ),
    ],
)
def test_a_problem_names_the_promotion_and_the_setting(
    settings: dict[str, object], problem: str
) -> None:
    kind = settings.pop("kind")

    with pytest.raises(PromoFileError) as error:
        promotion(str(kind), **settings)

    assert str(error.value).startswith("the promotions file has problems:\n  ")
    assert problem in str(error.value)


def test_every_problem_is_listed() -> None:
    text = (
        '[[promotion]]\nname = "First"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        '[[promotion]]\nbook = "fanduel"\nkind = "bonus_bet"\namount = -5\n'
    )

    with pytest.raises(PromoFileError) as error:
        parse_promotions(text)

    assert str(error.value).splitlines() == [
        "the promotions file has problems:",
        "  promotion 2: name: Field required",
        "  promotion 2: amount: Input should be greater than 0",
    ]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('games = ["Home"]\n', ""), "  promotion 1 (A): a boosted price needs its game"),
        (("odds = 130", 'odds = "high"'), "  promotion 1 (A): odds: Input should be"),
    ],
)
def test_a_boosted_price_s_problem_names_the_setting_not_the_kind(
    change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(PromoFileError) as error:
        parse_promotions(BOOSTED.replace(*change))

    assert str(error.value).splitlines()[1].startswith(problem)


def test_an_early_win_is_an_nba_moneyline_unless_another_sport_is_named() -> None:
    entry = promotion("early_win", margin=10, max_stake=25)

    assert isinstance(entry, EarlyWin)
    assert entry.margin == 10
    assert entry.max_stake == 25.0
    assert entry.sport == "basketball_nba"
    assert entry.markets == ("h2h",)
    assert entry.valued_sports == ("basketball_nba",)
    # Its one market can be named, as the file names it.
    named = promotion("early_win", margin=10, max_stake=25, markets=["h2h", "h2h"])
    assert named.markets == ("h2h",)
    # FanDuel and DraftKings both run it.
    assert promotion("early_win", margin=20, max_stake=25, book="draftkings").book == "draftkings"


def test_an_early_win_is_valued_only_in_the_sports_it_was_measured_for() -> None:
    football = promotion("early_win", margin=10, max_stake=25, sport=NFL)
    both = promotion("early_win", margin=10, max_stake=25, sport=[NFL, "basketball_nba"])

    # Kept, so the report can say why it values none there.
    assert football.sports == (NFL,)
    assert football.valued_sports == ()
    assert both.valued_sports == ("basketball_nba",)
    # Every other kind is valued in every sport it covers.
    boost = promotion("profit_boost", boost=50, max_stake=25, sport=[NFL, "basketball_nba"])
    assert boost.valued_sports == boost.sports == (NFL, "basketball_nba")


def test_an_early_win_takes_the_limits_every_kind_takes() -> None:
    entry = promotion(
        "early_win",
        margin=15,
        max_stake=50,
        min_odds=-300,
        max_odds=400,
        games=["Celtics"],
        expires=datetime(2030, 1, 6, 19, 0, tzinfo=EASTERN),
    )

    assert (entry.min_odds, entry.max_odds, entry.games) == (-300, 400, ("Celtics",))
    assert entry.accepts(entry.max_price or 0.0)


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"margin": 4}, "margin: Early Win was measured for leads of 5 to 20 points, not 4"),
        ({"margin": 21}, "not 21"),
        ({"margin": 10.5}, "margin: Input should be a valid integer"),
        ({"markets": ["spreads"]}, 'Early Win is on moneylines alone: markets = ["h2h"]'),
        ({"markets": ["h2h", "totals"]}, "Early Win is on moneylines alone"),
        ({"markets": ["outrights"]}, "Early Win is on moneylines alone"),
        ({"max_stake": None}, "max_stake: Field required"),
        ({"margin": None}, "margin: Field required"),
    ],
)
def test_an_early_win_that_was_not_measured_or_is_not_a_moneyline_is_refused(
    settings: dict[str, object], problem: str
) -> None:
    values = {"margin": 10, "max_stake": 25} | settings
    given = {key: value for key, value in values.items() if value is not None}

    with pytest.raises(PromoFileError) as error:
        promotion("early_win", **given)

    assert problem in str(error.value)


def test_every_kind_is_known_by_its_name_in_the_file() -> None:
    kinds = {type(entry).__name__: entry.kind for entry in load_promotions(EXAMPLE)}

    assert {name: KINDS[kind].__name__ for name, kind in kinds.items()} == {
        name: name for name in kinds
    }
    assert len(KINDS) == len(kinds)


def test_one_promotion_is_checked_on_its_own() -> None:
    settings = {"name": "Bonus", "book": "fanduel", "kind": "bonus_bet", "amount": 5}

    assert validate_promotion(settings) == promotion("bonus_bet", name="Bonus", amount=5)
    with pytest.raises(ValidationError) as refused:
        validate_promotion(settings | {"min_odds": 300, "max_odds": -200})
    assert [(issue["type"], issue["loc"]) for issue in refused.value.errors()] == [
        ("odds_order", ("bonus_bet",))
    ]


def test_a_setting_outside_any_promotion_is_a_problem() -> None:
    with pytest.raises(PromoFileError) as error:
        parse_promotions('promotions = "none"\n')

    assert "the promotions file: promotions: Extra inputs are not permitted" in str(error.value)


def test_a_file_that_is_not_toml() -> None:
    with pytest.raises(PromoFileError, match="not valid TOML"):
        parse_promotions("[[promotion]\n")


def test_a_missing_file_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(PromoFileError, match=r"no promotions file at .*promos\.toml\. Copy"):
        load_promotions(tmp_path / "promos.toml")


def test_a_file_that_cannot_be_read(tmp_path: Path) -> None:
    with pytest.raises(PromoFileError, match="could not be read"):
        load_promotions(tmp_path)

    binary = tmp_path / "promos.toml"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(PromoFileError, match=r"could not be read \(UnicodeDecodeError\)"):
        load_promotions(binary)


def test_load_promotions_reads_a_file(tmp_path: Path) -> None:
    path = tmp_path / "promos.toml"
    path.write_text(
        '[[promotion]]\nname = "A"\nbook = "draftkings"\nkind = "bonus_bet"\namount = 10\n',
        encoding="utf-8",
    )

    (entry,) = load_promotions(path)

    assert isinstance(entry, BonusBet)
    assert entry.book == "draftkings"


def test_a_parlay_boost_can_name_player_prop_markets() -> None:
    entry = promotion(
        "parlay_boost", boost=25, legs=2, max_stake=25, markets=["totals", "player_pass_yds"]
    )

    assert isinstance(entry, ParlayBoost)
    assert entry.prop_markets == ("player_pass_yds",)
    assert entry.main_markets == ("totals",)


def test_parlay_insurance_still_refuses_player_props() -> None:
    with pytest.raises(PromoFileError, match="only these markets are priced"):
        promotion("parlay_insurance", legs=4, max_stake=25, markets=["player_pass_yds"])
