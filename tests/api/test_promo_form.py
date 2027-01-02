"""Adding a promotion from the web app, and taking one out, over a made-up promotions file.

What the page says comes from the engine, so a promotion added is listed as `sportstools
promos --list` lists it. A refusal of one names the Add a promotion form's boxes where the
file's own checks name its settings. No test reads a real file or calls The Odds API: the
file is in the test's own folder, and nothing here reads a price.
"""

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api import promo_form
from sportstools.api.engine import Engine
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos import models
from sportstools.promos.models import PENNSYLVANIA, parse_promotions
from tests.api.builders import (
    FROM_APP,
    Recorder,
    log_in,
    make_client,
    make_engine,
    make_settings,
    network_client,
)

# The Thursday before the made-up promotions' Sunday.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)

PROMOS = "/api/promos"
REMOVE = "/api/promos/remove"

# What every promotion here has, and a bonus bet with it.
BASE = {
    "name": "Sunday bonus",
    "book": "fanduel",
    "expires": "2026-12-13T19:00",
    "terms": "One bet.",
}
BONUS = BASE | {"kind": "bonus_bet", "amount": 25}
BOOST = {
    "name": "Chiefs boost",
    "book": "draftkings",
    "kind": "profit_boost",
    "boost": 30,
    "max_stake": 50,
    "games": ["Chiefs"],
}

NIGHT = {
    "kind": "king_of_the_court",
    "stake": 5,
    "pool": 1000000,
    "kickoff_from": "2026-12-15",
    "kickoff_to": "2026-12-15",
}

# The Add a promotion form, whose boxes the page's refusals name.
PROMO_FORM = Path(__file__).parents[2] / "web" / "src" / "PromoForm.tsx"
MODELS = Path(models.__file__)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def engine(recorder: Recorder, settings: Settings) -> Engine:
    recorder.now = THURSDAY
    return make_engine(recorder, settings)


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


def add(client: TestClient, settings: dict[str, Any]) -> Any:
    return client.post(PROMOS, json=settings, headers=FROM_APP)


def remove(client: TestClient, name: str) -> Any:
    return client.post(REMOVE, json={"name": name}, headers=FROM_APP)


def flat(items: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """Every line of an outline, indented as the command line prints it."""
    return [
        line
        for item in items
        for line in ("  " * depth + item["text"], *flat(item["items"], depth + 1))
    ]


def listed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    settings: Settings,
) -> list[str]:
    """What `sportstools promos --list` prints for the file, at the engine's moment."""
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY)
    capsys.readouterr()
    status = main(["promos", "--list"], settings=settings)
    assert status == 0
    return capsys.readouterr().out.splitlines()


def test_a_promotion_added_is_listed_as_the_command_line_lists_it(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    response = add(client, BONUS)

    assert response.status_code == 200
    assert flat(response.json()["lines"]) == [
        "Added to the promotions file:",
        *listed(monkeypatch, capsys, settings),
    ]
    assert settings.promos_file.read_text(encoding="utf-8") == (
        "[[promotion]]\n"
        'name = "Sunday bonus"\n'
        'book = "fanduel"\n'
        'kind = "bonus_bet"\n'
        "amount = 25\n"
        "expires = 2026-12-13T19:00:00\n"
        'terms = "One bet."\n'
    )


def test_an_early_win_added_is_written_with_its_lead(
    client: TestClient, settings: Settings
) -> None:
    early_win = {
        "name": "Ten up",
        "book": "draftkings",
        "kind": "early_win",
        "margin": 10,
        "max_stake": 25,
    }

    response = add(client, early_win)

    assert response.status_code == 200
    assert flat(response.json()["lines"])[:2] == [
        "Added to the promotions file:",
        (
            "Ten up: DraftKings Early Win: a moneyline paid as a win once its team leads by 10 "
            "points, stake up to $25.00"
        ),
    ]
    # The NBA is its sport unless another is named, so the file leaves it out.
    assert settings.promos_file.read_text(encoding="utf-8") == (
        "[[promotion]]\n"
        'name = "Ten up"\n'
        'book = "draftkings"\n'
        'kind = "early_win"\n'
        "margin = 10\n"
        "max_stake = 25\n"
    )


def test_the_page_lists_each_promotion_by_its_name_once_added(client: TestClient) -> None:
    empty = client.get(PROMOS).json()
    assert empty["entered"] == []

    add(client, BONUS)
    add(client, BOOST)
    page = client.get(PROMOS).json()

    assert page["entered"] == ["Sunday bonus", "Chiefs boost"]
    assert [item["text"].split(":")[0] for item in page["promotions"]] == page["entered"]


def test_lines_typed_into_a_promotion_stay_on_its_own_card(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.write_text(
        '[[promotion]]\nname = "Sunday bonus"\nbook = "fanduel"\nkind = "bonus_bet"\n'
        'amount = 25\nterms = """\nOne bet.\n\nNo cash out.\n"""\n',
        encoding="utf-8",
    )
    add(client, BOOST | {"name": "Chiefs\nboost"})

    page = client.get(PROMOS).json()

    # One card a promotion, so the page's Remove under each card names its own promotion.
    assert page["entered"] == ["Sunday bonus", "Chiefs\nboost"]
    assert [item["text"] for item in page["promotions"]] == [
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "Chiefs",
    ]
    assert flat(page["promotions"])[2:5] == ["  Terms: One bet.", "    No cash out.", "Chiefs"]
    assert flat(page["promotions"])[5].startswith("  boost: DraftKings")


def test_a_promotion_is_added_after_those_typed_in_the_file(
    client: TestClient, settings: Settings
) -> None:
    typed = "# Mine, typed by hand.\n[[promotion]]\n" + "\n".join(
        f"{key} = {value!r}".replace("'", '"') for key, value in BOOST.items()
    )
    settings.promos_file.write_text(typed + "\n", encoding="utf-8")

    response = add(client, BONUS)

    assert response.status_code == 200

    text = settings.promos_file.read_text(encoding="utf-8")
    assert text.startswith(typed + "\n\n[[promotion]]\n")
    assert [promotion.name for promotion in parse_promotions(text)] == [
        "Chiefs boost",
        "Sunday bonus",
    ]


def test_every_box_a_refusal_names_is_on_the_form() -> None:
    form = PROMO_FORM.read_text(encoding="utf-8")
    boxes = [
        *promo_form.BOXES.values(),
        *promo_form.KIND_BOXES.values(),
        *promo_form.FUTURES_BOXES.values(),
    ]

    for box in boxes:
        # A label is given to a box, or to the helper that makes a checkbox, or is a legend.
        assert f'"{box.label}"' in form or f">{box.label}<" in form, box.label


def test_every_refusal_of_a_whole_promotion_has_words_for_the_form() -> None:
    raised = set(re.findall(r"PydanticCustomError\(\s*([A-Z_]+),", MODELS.read_text("utf-8")))

    assert {getattr(models, name) for name in raised} == set(promo_form.WHOLE)


def refusal(*problems: str) -> str:
    return "\n  ".join(["The promotion cannot be added:", *problems])


@pytest.mark.parametrize(
    ("changes", "problems"),
    [
        ({"amount": None}, ["Fill in Amount, in dollars."]),
        ({"name": ""}, ["Fill in Name."]),
        ({"amount": "ten"}, ["Amount, in dollars: a number of dollars, more than 0."]),
        ({"amount": -5}, ["Amount, in dollars: a number of dollars, more than 0."]),
        (
            {"book": "betrivers", "expires": "soon"},
            ["Book: FanDuel, DraftKings or BetMGM.", "Day it expires: a day, such as 2026-12-20."],
        ),
        ({"expires": "T19:00"}, ["Day it expires: a day, such as 2026-12-20."]),
        (
            {"min_odds": 50},
            ["Shortest odds: American odds are at least +100 or at most -100, not 50.0."],
        ),
        ({"min_odds": "+1-0"}, ["Shortest odds: American odds, such as -110 or +150."]),
        ({"min_odds": 300, "max_odds": -200}, ["Shortest odds are longer than Longest odds."]),
        (
            {"kickoff_from": "2026-12-14", "kickoff_to": "2026-12-13"},
            ["First day of games is after Last day of games."],
        ),
        ({"markets": []}, ["Tick one of the markets at least."]),
        ({"kind": "teaser"}, ["Pick the promotion's Kind."]),
        ({"kind": None}, ["Pick the promotion's Kind."]),
        ({"surprise": 1}, ["surprise: Extra inputs are not permitted"]),
        (
            {"kind": "deposit_match", "amount": 100},
            [
                "Fill in how much must be wagered: Playthrough, times the bonus, or Wagering, in "
                "dollars."
            ],
        ),
        (
            {"kind": "deposit_match", "amount": 0, "playthrough": 5},
            ["Bonus, in dollars: a number of dollars, more than 0."],
        ),
        (
            {"kind": "bet_and_get", "stake": 5, "reward": "A month of music"},
            ["Fill in Its worth to you, in dollars, which can be less than the reward's price."],
        ),
        (
            {
                "kind": "bet_and_get",
                "stake": 5,
                "bonus": 20,
                "requires_win": True,
                "over_several_bets": True,
            },
            [
                "Paid only if the bet wins is for one qualifying bet, and Wagered over more than "
                "one bet is for several: tick one or the other."
            ],
        ),
        (
            {"kind": "parlay_boost", "max_stake": 10, "legs": 3},
            ["Fill in Boost, in percent and Legs."],
        ),
        (
            {"kind": "profit_boost", "boost": 25, "max_stake": 10, "sgp_plus": True},
            [
                "It also takes SGP+ or SGPx is for a boost that takes parlays: tick It also takes "
                "a parlay."
            ],
        ),
        (
            {
                "kind": "parlay_boost",
                "boost": 25,
                "legs": 3,
                "max_stake": 10,
                "parlay_type": "across_games",
                "sgp_plus": True,
            },
            [
                "An SGP+ or SGPx holds a same-game parlay, which Parlays across games only leaves "
                "out: untick It also takes SGP+ or SGPx, or change Parlays it takes."
            ],
        ),
        (
            {"kind": "parlay_boost", "max_stake": 10, "boost_by_legs": {}},
            ["Fill in the boost for one number of legs at least."],
        ),
        (
            {"kind": "parlay_boost", "max_stake": 10, "boost_by_legs": {"2": 5, "3": "lots"}},
            ["The boost for 3 legs: a percentage, more than 0."],
        ),
        (
            {"kind": "parlay_insurance", "max_stake": 10, "legs": 1},
            ["Legs: a whole number of legs, 2 or more."],
        ),
        (
            {"kind": "no_sweat", "max_stake": 10, "refund": 120},
            ["Refund, in percent: a percentage, more than 0 and at most 100."],
        ),
        (
            {
                "kind": "boosted_price",
                "odds": 130,
                "max_stake": 10,
                "market": "h2h",
                "pick": "Chiefs",
                "expires": None,
            },
            ["Fill in Team, for the game the boosted price is on."],
        ),
        (
            {
                "kind": "boosted_price",
                "odds": 130,
                "max_stake": 10,
                "market": "h2h",
                "pick": "Chiefs",
                "games": ["Chiefs"],
                "expires": None,
            },
            ["Fill in Day of the game."],
        ),
        # Its expiry does not stand in for the day.
        (
            {
                "kind": "boosted_price",
                "odds": 130,
                "max_stake": 10,
                "market": "h2h",
                "pick": "Chiefs",
                "games": ["Chiefs"],
            },
            ["Fill in Day of the game."],
        ),
        (
            {
                "kind": "boosted_price",
                "odds": 130,
                "max_stake": 10,
                "market": "player_points",
                "pick": "Over",
                "games": ["Celtics"],
                "kickoff_to": "Sunday",
            },
            ["Day of the game: a day, such as 2026-12-20."],
        ),
        ({"kind": "early_win", "max_stake": 25}, ["Fill in Lead it needs, in points."]),
        (
            {"kind": "early_win", "margin": 25, "max_stake": 25},
            [
                "Lead it needs, in points: Early Win was measured for leads of 5 to 20 points, "
                "not 25."
            ],
        ),
        (
            {"kind": "early_win", "margin": 10.5, "max_stake": 25},
            ["Lead it needs, in points: a whole number of points, such as 10."],
        ),
        (
            {"kind": "early_win", "margin": 10},
            ["Fill in Stake up to, in dollars."],
        ),
        # Its form has no markets to tick, so a request that sends some is told in the
        # file's words, not sent to a box that is not there.
        (
            {"kind": "early_win", "margin": 10, "max_stake": 25, "markets": ["spreads"]},
            ['markets: Early Win is on moneylines alone: markets = ["h2h"]'],
        ),
        (
            {"kind": "early_win", "margin": 10, "max_stake": 25, "markets": []},
            ['markets: Early Win is on moneylines alone: markets = ["h2h"]'],
        ),
        ({"kind": "king_of_the_court", "stake": 5, "pool": 1000000}, ["Fill in Day of the games."]),
        (
            NIGHT | {"pool": 0, "entrants": 1.5},
            [
                "Bonus bets shared out, in dollars: a number of dollars, more than 0.",
                "People who enter: a whole number, 1 or more.",
            ],
        ),
        (
            NIGHT | {"kickoff_to": "2026-12-20"},
            ["Day of the games is one day: King of the Court is for one night."],
        ),
        (
            NIGHT | {"games": ["Celtics"]},
            ["King of the Court goes to the leader of the whole night, so it names no teams."],
        ),
        (
            NIGHT | {"sport": "americanfootball_nfl"},
            ['sport: King of the Court is on the NBA alone: sport = "basketball_nba"'],
        ),
        (
            {"markets": ["outrights"], "sport": " ", "kickoff_to": "2026-12-13"},
            ["Competition: A sport needs a name, as The Odds API spells it."],
        ),
        (
            {"games": ["Chiefs", " "]},
            ["Teams: A team needs a name, or a part of one: take out any blank."],
        ),
        (
            {
                "markets": ["outrights"],
                "sport": "americanfootball_nfl_super_bowl_winner",
                "kickoff_to": "2026-12-13",
            },
            [
                "A futures bet has no game to kick off: leave First day of games and Last day of "
                "games empty."
            ],
        ),
        (
            {
                "kind": "deposit_match",
                "amount": 100,
                "wagering": 500,
                "markets": ["outrights"],
                "sport": "americanfootball_nfl_super_bowl_winner",
            },
            ["Only a profit boost, a bonus bet or a no-sweat bet can be used on a futures bet."],
        ),
    ],
)
def test_a_refusal_names_the_form_s_boxes(
    client: TestClient,
    settings: Settings,
    changes: dict[str, Any],
    problems: list[str],
) -> None:
    # Another kind starts from what every promotion has, without a bonus bet's amount.
    other = changes.get("kind") in set(models.KINDS) - {"bonus_bet"}
    response = add(client, (BASE if other else BONUS) | changes)

    assert response.status_code == 422
    assert response.json() == {"detail": refusal(*problems)}
    assert not settings.promos_file.exists()


def test_a_request_that_is_not_a_promotion_s_settings_is_refused_in_words(
    client: TestClient, settings: Settings
) -> None:
    response = client.post(PROMOS, json=["Sunday bonus"], headers=FROM_APP)

    assert response.status_code == 422
    assert response.json() == {"detail": refusal("Input should be a valid dictionary.")}
    assert not settings.promos_file.exists()


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        (
            {"name": "SUNDAY BONUS", "book": "draftkings"},
            "The promotions file has a promotion named 'SUNDAY BONUS' already. Give this one "
            "another name",
        ),
        (
            {"name": "Last week", "expires": "2026-12-06"},
            "Last week expired Sun Dec 6, 11:59 PM EST, so it was not added",
        ),
    ],
)
def test_a_promotion_the_file_cannot_take_says_why_in_the_engine_s_words(
    client: TestClient, settings: Settings, changes: dict[str, Any], detail: str
) -> None:
    add(client, BONUS)
    before = settings.promos_file.read_text(encoding="utf-8")

    response = add(client, BONUS | changes)

    assert response.status_code == 409
    assert response.json() == {"detail": detail}
    assert settings.promos_file.read_text(encoding="utf-8") == before


def test_a_file_with_problems_is_not_added_to(client: TestClient, settings: Settings) -> None:
    settings.promos_file.write_text("[[promotion]]\nname = 1\n", encoding="utf-8")

    response = add(client, BONUS)

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The promotions file has problems:")
    assert settings.promos_file.read_text(encoding="utf-8") == "[[promotion]]\nname = 1\n"


def test_a_file_with_a_blank_team_is_refused_by_name_until_the_file_is_put_right(
    client: TestClient, settings: Settings
) -> None:
    add(client, BOOST)
    right = settings.promos_file.read_text(encoding="utf-8")
    wrong = right.replace('games = ["Chiefs"]', 'games = ["Chiefs", ""]')
    settings.promos_file.write_text(wrong, encoding="utf-8")

    # As with any other problem in the file, the page can neither add to it nor take one out.
    for response in (client.get(PROMOS), add(client, BONUS), remove(client, "Chiefs boost")):
        assert response.status_code == 409
        assert response.json() == {
            "detail": "The promotions file has problems:\n  promotion 1 (Chiefs boost): games: a "
            "team needs a name, or a part of one: take out any blank"
        }
    assert settings.promos_file.read_text(encoding="utf-8") == wrong

    settings.promos_file.write_text(right, encoding="utf-8")
    assert client.get(PROMOS).json()["entered"] == ["Chiefs boost"]


def test_a_promotion_taken_out_is_gone_from_the_file_and_the_page(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    add(client, BOOST)
    add(client, BONUS)
    # The command line puts a blank line between promotions: the bonus bet is the second.
    both = listed(monkeypatch, capsys, settings)
    bonus_lines = both[both.index("") + 1 :]

    response = remove(client, "sunday bonus")

    assert response.status_code == 200
    assert flat(response.json()["lines"]) == ["Removed from the promotions file:", *bonus_lines]
    page = client.get(PROMOS).json()
    assert page["entered"] == ["Chiefs boost"]


def test_a_name_no_promotion_has_takes_nothing_out(client: TestClient, settings: Settings) -> None:
    add(client, BONUS)
    before = settings.promos_file.read_text(encoding="utf-8")

    response = remove(client, "Gone already")

    assert response.status_code == 409
    assert response.json() == {
        "detail": "No promotion in the promotions file is named 'Gone already'"
    }
    assert settings.promos_file.read_text(encoding="utf-8") == before


def test_a_name_left_empty_is_refused(client: TestClient) -> None:
    response = remove(client, "  ")

    assert response.status_code == 422


def test_a_promotion_added_or_taken_out_takes_the_ones_that_are_over_with_it(
    client: TestClient, recorder: Recorder
) -> None:
    add(client, BONUS)
    recorder.now = THURSDAY + timedelta(days=4)
    opened = client.get(PROMOS).json()

    added = add(client, BOOST)
    between = client.get(PROMOS).json()

    assert opened["remarks"][-1] == "Expired and left out: Sunday bonus"
    gone = "Expired and removed from the promotions file: Sunday bonus"
    assert flat(added.json()["lines"])[-1] == gone
    assert (between["entered"], between["remarks"]) == (["Chiefs boost"], [])
    add(client, BOOST | {"name": "Monday boost", "expires": "2026-12-15"})
    recorder.now = THURSDAY + timedelta(days=6)

    removed = remove(client, "Chiefs boost")

    gone = "Expired and removed from the promotions file: Monday boost"
    assert flat(removed.json()["lines"])[-1] == gone
    after = client.get(PROMOS).json()
    assert after["remarks"] == ["No promotion in the file is active."]


@pytest.mark.parametrize(("path", "body"), [(PROMOS, BONUS), (REMOVE, {"name": "Sunday bonus"})])
def test_only_the_web_app_can_change_the_promotions_file(
    client: TestClient, settings: Settings, path: str, body: dict[str, Any]
) -> None:
    add(client, BONUS)
    before = settings.promos_file.read_text(encoding="utf-8")

    response = client.post(path, json=body)

    assert response.status_code == 403
    assert settings.promos_file.read_text(encoding="utf-8") == before


def test_changing_the_promotions_file_needs_a_login_on_a_network(
    engine: Engine, settings: Settings
) -> None:
    device = network_client(engine)

    refused = device.post(PROMOS, json=BONUS, headers=FROM_APP)

    assert refused.status_code == 401
    assert refused.json() == {"detail": NOT_LOGGED_IN}
    assert not settings.promos_file.exists()
    log_in(device)
    added = device.post(PROMOS, json=BONUS, headers=FROM_APP)
    removed = device.post(REMOVE, json={"name": "Sunday bonus"}, headers=FROM_APP)

    assert (added.status_code, removed.status_code) == (200, 200)
    assert settings.promos_file.read_text(encoding="utf-8") == ""
