"""The review page, run on made-up weeks. Nothing here reads nflverse or a real league."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools.cli import main
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.review.report import NOTES, TABLE_HEADER
from sportstools.review.season import NO_TEAM
from tests.api.builders import (
    ReviewRecorder,
    leagues_from,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, league_json, standard_dataset
from tests.review.builders import (
    cut_each_week,
    review_dataset,
    review_sleeper,
    without_game,
)

REVIEW = "/api/review"
LEAGUES = [
    {"league_id": LEAGUE_ID, "name": "Synthetic League"},
    {"league_id": OTHER_LEAGUE_ID, "name": "Commissioner Only"},
]
SOURCE = "Projections: the baseline, an average of each player's recent games."


@pytest.fixture
def recorder() -> ReviewRecorder:
    """The made-up league of the review command's tests, with no leagues before 2026."""
    return ReviewRecorder(leagues_from(review_sleeper()), review_dataset())


def test_the_review_grades_every_finished_week(client: TestClient) -> None:
    body = client.get(REVIEW).json()

    assert (body["season"], body["seasons"], body["week"]) == (2026, [2026], None)
    assert body["finished"] == list(range(1, 15))
    assert body["title"] == "Review of the lineups you set in weeks 1 to 14 of 2026"
    assert body["source"] == SOURCE
    assert body["message"] is None
    # The command line's notes, but for the places two of them send you to.
    assert body["notes"] == [
        *NOTES[:2],
        (
            "The tool's lineup is the one the league's Lineup tab would have picked from your "
            "lineup and bench, with each week projected from only the results before it."
        ),
        (
            "A stated percentage is the probability the tool gave that its pick would outscore "
            "yours. One season of calls is too few to judge those figures by: the Backtest "
            "page checks them on many more."
        ),
        *NOTES[4:],
        ATTRIBUTION,
    ]
    assert body["leagues"] == LEAGUES
    # The season's first league is the one reviewed when none is asked for.
    assert body["league"] == LEAGUE_ID
    [team] = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert team["skipped"] is None
    weeks, best, tool, record = team["summary"]
    assert weeks == {"text": "3 weeks reviewed, from week 5 to week 14.", "items": []}
    assert best["text"].startswith("Your lineups scored 193.58 points.")
    # Where the tool's difference comes from is under the line that leads into it.
    assert tool["text"].endswith("That difference is made of:")
    assert [item["text"][:6] for item in tool["items"]] == ["-3.50 ", "+6.00 "]
    assert record["text"].startswith("Record: 1-1 as played.")
    assert team["table"] == {
        "header": list(TABLE_HEADER),
        "rows": [
            ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"],
            ["13", "67.42", "67.42", "0.00", "67.42", "+0.00", "Won 67.42 to 50.00"],
            ["14", "67.16", "73.16", "6.00", "61.16", "-6.00", ""],
        ],
    }
    five, thirteen, fourteen = team["weeks"]
    assert five == item(
        "Week 5",
        item(
            "The tool would have started",
            item(
                "Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It "
                "stated 55%."
            ),
        ),
        item(
            "The best lineup started",
            item("Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10"),
            item("Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50"),
        ),
    )
    assert thirteen == item(
        "Week 13: you set the best lineup there was, and the tool would have set the same one."
    )
    assert fourteen["text"] == "Week 14"


def test_another_league_is_reviewed_alone(recorder: ReviewRecorder, client: TestClient) -> None:
    body = client.get(REVIEW, params={"league": OTHER_LEAGUE_ID}).json()

    assert (body["league"], body["leagues"]) == (OTHER_LEAGUE_ID, LEAGUES)
    [other] = body["teams"]
    assert other["league"]["name"] == "Commissioner Only"
    assert (other["skipped"], other["summary"], other["weeks"]) == (NO_TEAM, [], [])
    assert other["table"]["rows"] == []
    # The league not chosen is not read, so it is not reviewed.
    assert not [path for path in recorder.sleeper.requests if f"/league/{LEAGUE_ID}/" in path]


def test_only_the_chosen_league_is_read(recorder: ReviewRecorder, client: TestClient) -> None:
    client.get(REVIEW, params={"league": LEAGUE_ID})

    assert not [path for path in recorder.sleeper.requests if OTHER_LEAGUE_ID in path]


@pytest.mark.parametrize("league", ["900000000000000009", "not a league", ""])
def test_a_league_not_in_the_season_falls_back_to_the_first(
    client: TestClient, league: str
) -> None:
    body = client.get(REVIEW, params={"league": league}).json()

    assert body["league"] == LEAGUE_ID
    assert [team["league"]["league_id"] for team in body["teams"]] == [LEAGUE_ID]


def test_a_league_of_another_season_falls_back_to_that_seasons_first(
    recorder: ReviewRecorder, client: TestClient
) -> None:
    earlier = [league_json(league_id="800000000000002024", name="Older League", season="2024")]
    recorder.sleeper.routes[leagues_path(2024)] = earlier

    body = client.get(REVIEW, params={"season": 2024, "league": OTHER_LEAGUE_ID}).json()

    assert body["leagues"] == [{"league_id": "800000000000002024", "name": "Older League"}]
    assert body["league"] == "800000000000002024"


def test_a_league_is_kept_with_a_week(client: TestClient) -> None:
    body = client.get(REVIEW, params={"week": 13, "league": OTHER_LEAGUE_ID}).json()

    assert (body["week"], body["league"]) == (13, OTHER_LEAGUE_ID)
    assert [team["league"]["league_id"] for team in body["teams"]] == [OTHER_LEAGUE_ID]


def item(text: str, *items: dict[str, Any]) -> dict[str, Any]:
    return {"text": text, "items": list(items)}


def texts(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, each line before the ones under it."""
    return [line for found in items for line in [found["text"], *texts(found["items"])]]


def test_the_review_says_what_the_command_says(
    recorder: ReviewRecorder, client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = client.get(REVIEW).json()
    settings = make_settings(tmp_path / "cli")
    main(["review"], settings=settings, client=recorder.sleeper.client(), dataset=review_dataset())
    printed = capsys.readouterr().out

    team = body["teams"][0]
    # Two notes name the page's tab and the Backtest page where the command names commands.
    lines = [body["title"], body["source"], *body["notes"][:2], *body["notes"][4:]]
    lines += [*texts(team["summary"]), *texts(team["weeks"])]
    for line in lines:
        assert line in printed
    for row in team["table"]["rows"]:
        assert "".join(row[:-1]).replace(" ", "") in printed.replace(" ", "")


def test_one_week_is_reviewed_alone(client: TestClient) -> None:
    body = client.get(REVIEW, params={"week": 13}).json()

    assert body["week"] == 13
    assert body["finished"] == list(range(1, 15))
    assert body["title"] == "Review of the lineups you set in week 13 of 2026"
    assert [week["text"][:7] for week in body["teams"][0]["weeks"]] == ["Week 13"]


def test_a_week_not_finished_has_nothing_to_review(client: TestClient) -> None:
    body = client.get(REVIEW, params={"week": 15}).json()

    assert body["message"] == (
        "Week 15 of 2026 is not finished, or nflverse has not published its results yet."
    )
    assert (body["teams"], body["title"], body["finished"]) == ([], "", list(range(1, 15)))


def test_the_weeks_end_with_the_league_s_last(recorder: ReviewRecorder, client: TestClient) -> None:
    # Four teams play two rounds, so the playoffs of weeks 12 and 13 end in week 13.
    ends = {"playoff_week_start": 12, "playoff_teams": 4}
    recorder.sleeper.routes[leagues_path(2026)][0] = league_json(
        settings=league_json()["settings"] | ends
    )

    every = client.get(REVIEW).json()
    after = client.get(REVIEW, params={"week": 14}).json()

    assert every["finished"] == list(range(1, 14))
    assert every["title"] == "Review of the lineups you set in weeks 1 to 13 of 2026"
    shown = [week["text"].split(":")[0] for week in every["teams"][0]["weeks"]]
    assert shown == ["Week 5", "Week 13"]
    assert after["message"] == (
        "Week 14 comes after this league's last week, week 13, so it is not reviewed."
    )
    assert (after["teams"], after["title"], after["finished"]) == ([], "", list(range(1, 14)))


@pytest.mark.parametrize("back", [False, True], ids=["still out", "back"])
def test_the_weeks_end_with_the_week_a_league_that_cut_a_team_each_week_ended(
    recorder: ReviewRecorder, client: TestClient, back: bool
) -> None:
    """Sleeper lists it as complete, and its matchups show that it was down to its winner,
    the test manager's team, after week 13."""
    cut_each_week(recorder.sleeper, range(1, 15), back=back)

    every = client.get(REVIEW).json()
    after = client.get(REVIEW, params={"week": 14}).json()

    assert every["finished"] == list(range(1, 14))
    assert every["title"] == "Review of the lineups you set in weeks 1 to 13 of 2026"
    shown = [week["text"].split(":")[0] for week in every["teams"][0]["weeks"]]
    assert shown == ["Week 5", "Week 13"]
    assert after["message"] == (
        "Week 14 comes after this league's last week, week 13, so it is not reviewed."
    )
    assert (after["teams"], after["finished"]) == ([], list(range(1, 14)))


def test_a_season_with_no_finished_week_has_nothing_to_review(
    recorder: ReviewRecorder, client: TestClient
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)
    recorder.dataset = Dataset(standard.logs, standard.positions, unplayed)

    body = client.get(REVIEW).json()

    assert body["message"] == "No week of 2026 is finished yet, so there is nothing to review."
    assert (body["teams"], body["finished"]) == ([], [])
    # The leagues are still there to choose from.
    assert (body["leagues"], body["league"]) == (LEAGUES, LEAGUE_ID)
    assert not [path for path in recorder.sleeper.requests if "/matchups/" in path]


def test_an_earlier_season_can_be_chosen(recorder: ReviewRecorder, client: TestClient) -> None:
    recorder.sleeper.routes[leagues_path(2024)] = [league_json(season="2024")]

    body = client.get(REVIEW, params={"season": 2024}).json()

    assert body["seasons"] == [2026, 2024]
    assert body["season"] == 2024
    # The made-up results are all from 2026, so 2024 has no finished week.
    assert body["message"] == "No week of 2024 is finished yet, so there is nothing to review."
    assert [2023, 2024] in recorder.seasons


def test_a_season_without_leagues_is_not_found(client: TestClient) -> None:
    response = client.get(REVIEW, params={"season": 2019})

    assert response.status_code == 404
    assert response.json() == {"detail": "Test Manager has no NFL leagues in 2019."}


@pytest.mark.parametrize("params", [{"week": 0}, {"week": 19}, {"season": "last"}])
def test_a_week_or_season_that_cannot_be_one_is_refused(
    client: TestClient, params: dict[str, Any]
) -> None:
    assert client.get(REVIEW, params=params).status_code == 422


def test_the_review_needs_a_sleeper_username(recorder: ReviewRecorder, tmp_path: Path) -> None:
    engine = make_engine(recorder, make_settings(tmp_path, username=None))

    response = make_client(engine).get(REVIEW)

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")


def test_a_season_that_is_over_links_to_its_review(
    recorder: ReviewRecorder, client: TestClient
) -> None:
    recorder.sleeper.routes["/state/nfl"] |= {"season_type": "post", "week": 1}
    recorder.sleeper.routes[leagues_path(2027)] = []

    response = client.get("/api/overview")

    assert response.status_code == 404
    review = response.json()["review"]
    assert review == {
        "season": 2026,
        "week": None,
        "text": "Review the lineups you set in 2026",
    }
    # The review the link opens has that season's finished weeks.
    body = client.get(REVIEW, params={"season": review["season"]}).json()
    assert (body["season"], body["message"]) == (2026, None)


def test_a_week_that_waits_for_its_last_game_is_not_there_to_choose_yet(
    recorder: ReviewRecorder, client: TestClient
) -> None:
    recorder.dataset = without_game(review_dataset(), 14, "KC", after=timedelta(hours=8))

    every = client.get(REVIEW).json()
    asked = client.get(REVIEW, params={"week": 14}).json()

    assert every["finished"] == list(range(1, 14))
    assert every["message"] is None
    assert every["source"] == (
        f"{SOURCE} Week 14 is over and not graded yet: it waits for nflverse's statistics of DAL "
        "at KC."
    )
    assert asked["message"] == "Week 14 of 2026 waits for nflverse's statistics of DAL at KC."
    assert (asked["teams"], asked["title"]) == ([], "")


def test_a_week_with_nothing_finished_before_it_says_what_the_season_waits_for(
    recorder: ReviewRecorder, client: TestClient
) -> None:
    standard = review_dataset()
    first = Schedule(
        game if game.week == 1 else replace(game, played=False) for game in standard.schedule.games
    )
    waiting = replace(standard, schedule=first)
    recorder.dataset = without_game(waiting, 1, "KC", after=timedelta(hours=8))

    # Whichever week is asked for, week 1 is what the review waits for.
    for week in ({}, {"week": 1}, {"week": 2}):
        assert client.get(REVIEW, params=week).json()["message"] == (
            "Week 1 of 2026 waits for nflverse's statistics of DAL at KC, so there is nothing to "
            "review yet."
        )
