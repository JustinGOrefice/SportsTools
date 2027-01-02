"""Promotions on a futures bet: who wins a competition (#51). Every price here is made up."""

import pytest

from sportstools.odds.consensus import fair_chances
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import Event
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.models import AnyPromotion, PromoFileError
from sportstools.promos.optimizer import (
    FUTURES_NO_HEDGE,
    NO_FIT,
    Recommendation,
    position,
    recommend,
)
from sportstools.promos.report import PromoReport, render_list, render_text
from tests.promos.builders import (
    FINAL,
    NOW,
    SUPER_BOWL,
    book,
    competition,
    moneyline,
    outrights,
    price,
    promotion,
)

FIELD = (("Alpha", 250), ("Bravo", 400), ("Charlie", 600), ("Delta", 1200))
NAMES = tuple(name for name, _ in FIELD)


def futures(**settings: object) -> AnyPromotion:
    values: dict[str, object] = {"sport": SUPER_BOWL, "markets": ["outrights"]} | settings
    return promotion(values.pop("kind", "profit_boost"), **values)  # type: ignore[arg-type]


def boost(**settings: object) -> AnyPromotion:
    return futures(boost=50, max_stake=20, **settings)


def market() -> Event:
    """Three books price the whole field. A fourth leaves Delta out, so it is not counted."""
    return competition(
        book("fanduel", outrights(*FIELD)),
        book(
            "draftkings",
            outrights(("Alpha", 240), ("Bravo", 380), ("Charlie", 650), ("Delta", 1400)),
        ),
        book(
            "pinnacle", outrights(("Alpha", 260), ("Bravo", 420), ("Charlie", 600), ("Delta", 1100))
        ),
        book("betmgm", outrights(("Alpha", 200), ("Bravo", 300), ("Charlie", 500))),
    )


def one(entry: AnyPromotion, events: list[Event] | None = None, **kwargs: object) -> Recommendation:
    found = recommend(
        [entry], {SUPER_BOWL: [market()] if events is None else events}, NOW, **kwargs
    )  # type: ignore[arg-type]
    (recommendation,) = found
    return recommendation


def consensus(name: str, method: str = "power") -> float:
    """The fair chance of one outcome, from the three books that price the whole field."""
    index = [team for team, _ in FIELD].index(name)
    books = [
        [odds for _, odds in FIELD],
        [240, 380, 650, 1400],
        [260, 420, 600, 1100],
    ]
    chances = [
        fair_probabilities([price(odds) for odds in prices], method)[index]  # type: ignore[arg-type]
        for prices in books
    ]
    return sum(chances) / len(chances)


# The file


@pytest.mark.parametrize("kind", ["profit_boost", "bonus_bet", "no_sweat"])
def test_a_single_bet_kind_takes_a_futures_market(kind: str) -> None:
    settings = {"profit_boost": {"boost": 25, "max_stake": 10}, "bonus_bet": {"amount": 10}}
    entry = futures(kind=kind, **settings.get(kind, {"max_stake": 10}))

    assert entry.futures
    assert entry.markets == ("outrights",)
    assert entry.sports == (SUPER_BOWL,)


@pytest.mark.parametrize(
    "settings",
    [
        {"kind": "parlay_boost", "boost": 20, "legs": 3, "max_stake": 10},
        {"kind": "parlay_insurance", "legs": 4, "max_stake": 10},
        {"kind": "deposit_match", "amount": 50, "playthrough": 5},
        {"kind": "bet_and_get", "stake": 5, "bonus": 50},
    ],
)
def test_other_kinds_refuse_a_futures_market(settings: dict[str, object]) -> None:
    with pytest.raises(PromoFileError, match="only a profit boost, a bonus bet or a no-sweat"):
        futures(**settings)


def test_a_futures_market_is_named_alone() -> None:
    with pytest.raises(PromoFileError, match="a futures market is a competition's alone"):
        futures(kind="bonus_bet", amount=10, markets=["outrights", "h2h"])


def test_a_futures_bet_takes_no_kickoff_window() -> None:
    with pytest.raises(PromoFileError, match="a futures bet has no game to kick off"):
        boost(kickoff_to=FINAL)


def test_a_game_promotion_is_not_a_futures_one() -> None:
    assert not promotion("bonus_bet", amount=10).futures


def test_its_games_pick_outcomes_and_not_events() -> None:
    entry = boost(games=["char"])

    assert entry.names(market())
    assert entry.picks("Charlie")
    assert not entry.picks("Alpha")
    assert boost().picks("Alpha")
    assert boost(games=["Sao"]).picks("São Example")
    assert boost(games=["St Sample"]).picks("St. Sample")
    assert not boost(games=["St Sample"]).picks("West Sample")


# The recommendation


def test_a_profit_boost_goes_on_the_outcome_worth_the_most() -> None:
    entry = boost()
    recommendation = one(entry)

    assert recommendation.unhedged is not None
    (leg,) = recommendation.unhedged.legs
    assert leg.market == "outrights"
    assert leg.book == "fanduel"
    # Three books price the whole field; the fourth leaves an outcome out.
    assert leg.chance.books == 3
    values = {
        name: position(entry, price(odds)).expected_value(consensus(name))  # type: ignore[arg-type]
        for name, odds in FIELD
    }
    best = max(values, key=lambda name: values[name])
    assert leg.outcome.name == best
    assert leg.probability == pytest.approx(consensus(best))
    assert recommendation.unhedged.expected_value == pytest.approx(values[best])


def test_a_futures_bet_is_never_hedged() -> None:
    recommendation = one(boost())

    assert recommendation.hedged is None
    assert recommendation.no_hedge == FUTURES_NO_HEDGE


def test_it_says_what_the_other_way_of_taking_the_margin_out_would_give() -> None:
    entry = boost()
    recommendation = one(entry)

    assert recommendation.unhedged is not None
    (leg,) = recommendation.unhedged.legs
    other = consensus(leg.outcome.name, "multiplicative")
    value = position(entry, leg.price).expected_value(other)  # type: ignore[arg-type]
    (remark,) = recommendation.remarks
    assert "the same share from every price" in remark
    assert f"{other:.1%}" in remark
    assert f"${value:,.2f}" in remark.replace("-$", "$")


def test_the_remark_names_the_power_method_when_the_other_one_is_used() -> None:
    recommendation = one(boost(), method="multiplicative")

    (remark,) = recommendation.remarks
    assert remark.startswith("With the margin taken out as more of it from the longer prices")


def test_no_remark_when_the_other_method_has_no_chance_for_the_bet() -> None:
    entry = boost()
    events = [market()]
    original = fair_chances

    def without_the_other(games: object, method: str = "power") -> object:
        return original(games, method) if method == "power" else {}  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("sportstools.promos.optimizer.fair_chances", without_the_other)
        recommendation = one(entry, events)

    assert recommendation.unhedged is not None
    assert recommendation.remarks == ()


def test_its_games_keep_to_the_outcomes_named() -> None:
    recommendation = one(boost(games=["Alpha"]))

    assert recommendation.unhedged is not None
    assert recommendation.unhedged.legs[0].outcome.name == "Alpha"


def test_an_outcome_no_book_prices_is_named() -> None:
    alpha, both = one(boost(games=["Alpha"])), one(boost(games=["Alpha", "Nobody"]))
    alone = one(boost(games=["Nobody"]))

    # A competition's outcomes are no teams of a game, so nothing is said of a listed game.
    said = "No book read prices an outcome called Nobody. Check the name."
    assert alone.remarks == (NO_FIT, said)
    assert both.unhedged == alpha.unhedged
    assert both.remarks == (*alpha.remarks, said)
    # With no outcome priced there is nothing to look for the name in.
    assert one(boost(games=["Nobody"]), [competition()]).remarks == ()


def test_odds_limits_are_kept_on_a_futures_market() -> None:
    recommendation = one(boost(max_odds=300))

    assert recommendation.unhedged is not None
    assert recommendation.unhedged.legs[0].outcome.name == "Alpha"


def test_a_bonus_bet_goes_long_on_a_futures_market() -> None:
    recommendation = one(futures(kind="bonus_bet", amount=10))

    assert recommendation.unhedged is not None
    assert recommendation.unhedged.legs[0].outcome.name == "Delta"


def test_a_competition_that_has_started_is_left_out() -> None:
    late = competition(book("fanduel", outrights(*FIELD)), kickoff=NOW)

    recommendation = one(boost(), [late])

    assert recommendation.unhedged is None
    assert recommendation.no_hedge == FUTURES_NO_HEDGE


def test_a_market_not_on_the_list_is_named() -> None:
    recommendation = one(boost(), offered=PaMarkets(frozenset({("fanduel", NFL, "h2h")})))

    assert recommendation.unhedged is None
    (remark,) = recommendation.remarks
    assert "None of its markets is on your Pennsylvania markets list at FanDuel" in remark
    assert "outrights. Add one" in remark


def test_a_listed_market_is_used() -> None:
    offered = PaMarkets(frozenset({("fanduel", SUPER_BOWL, "outrights")}))

    recommendation = one(boost(), offered=offered)

    assert recommendation.unhedged is not None
    assert recommendation.no_hedge == FUTURES_NO_HEDGE


def test_a_game_promotion_is_not_given_the_futures_remark() -> None:
    game = competition(
        book("fanduel", moneyline(-150, 130)),
        book("draftkings", moneyline(-145, 125)),
        sport=NFL,
        home_team="Home Team",
        away_team="Away Team",
    )

    (recommendation,) = recommend([promotion("bonus_bet", amount=10)], {NFL: [game]}, NOW)

    assert recommendation.remarks == ()
    assert recommendation.no_hedge is None


# The report


def report(entry: AnyPromotion, **kwargs: object) -> str:
    return render_text(PromoReport(NOW, [one(entry, **kwargs)]))  # type: ignore[arg-type]


def test_the_report_names_the_competition_and_when_it_settles() -> None:
    text = report(boost())

    assert " to win +" in text
    assert "Made-up Bowl Winner, played from Sun Feb 7 2027, 11:30 PM UTC" in text
    assert "Settles once the competition is decided, no sooner than Sun Feb 7 2027" in text
    assert "your bankroll rules count it as held back" in text
    assert f"  {FUTURES_NO_HEDGE}" in text
    assert "Limits: a futures bet on who wins americanfootball_nfl_super_bowl_winner" in text


def test_a_bonus_bet_on_a_futures_market_waits_for_its_winnings() -> None:
    text = report(futures(kind="bonus_bet", amount=10))

    assert "Until then its winnings wait." in text
    assert "held back" not in text


def test_the_report_names_the_outcomes_a_promotion_keeps_to() -> None:
    assert "outcomes with: Alpha" in report(boost(games=["Alpha"]))


def test_a_competition_without_a_title_is_named_by_its_key() -> None:
    untitled = competition(book("fanduel", outrights(*FIELD)), title=None)

    text = report(boost(), events=[untitled])

    assert f"{SUPER_BOWL}, played from" in text


def test_the_list_shows_a_futures_promotion() -> None:
    text = render_list([boost()], NOW)

    assert "50% profit boost" in text
    assert "a futures bet on who wins" in text
    assert FINAL.year == 2027
