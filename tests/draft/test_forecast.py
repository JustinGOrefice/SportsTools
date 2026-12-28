"""The forecast of a season yet to begin: the terms it goes by, the places on a depth chart and
the rows it ships with. Every player here is made up."""

import math
from dataclasses import replace

import pytest

from sportstools.draft.forecast import (
    CHARTED,
    FITTED,
    POSITIONS,
    ROOKIE_GAMES,
    SEASONS_AHEAD,
    UNDRAFTED,
    USUAL_STARTERS,
    Candidate,
    Listed,
    PlayedSeason,
    PositionFit,
    later_terms,
    new_terms,
    pick_terms,
    places,
    played_terms,
)

FULL = PlayedSeason(170.0, 17, 17, "KC")


def rookie(position: str = "RB", nfl_pick: int = 3, place: int | None = None) -> Candidate:
    return Candidate(position, nfl_pick=nfl_pick, age=22.0, team="KC", place=place)


def veteran(*played: PlayedSeason | None, age: float = 26.0, team: str | None = "KC") -> Candidate:
    seasons = (*played, None, None, None)[:3]
    return Candidate("WR", seasons, years=5, age=age, team=team)


def test_a_rookie_is_a_player_in_his_first_season_with_no_game_behind_him() -> None:
    assert rookie().is_rookie
    assert not replace(rookie(), years=1).is_rookie
    assert not replace(rookie(), played=(FULL, None, None)).is_rookie


def test_a_team_is_new_when_he_did_not_play_for_it_last() -> None:
    assert not veteran(FULL).is_new_here
    assert veteran(FULL, team="GB").is_new_here
    # His last season counts, and a season he missed says nothing of a team.
    assert veteran(None, replace(FULL, team="GB")).is_new_here
    assert not veteran(FULL, replace(FULL, team="GB")).is_new_here
    assert veteran(replace(FULL, team="GB"), FULL).is_new_here
    assert not veteran(FULL, team=None).is_new_here
    assert not rookie().is_new_here


def test_a_pick_counts_less_the_later_it_is_and_none_past_the_last() -> None:
    assert pick_terms(rookie(nfl_pick=4)) == [1.0, pytest.approx(6 / 8)]
    assert pick_terms(rookie(nfl_pick=300)) == pick_terms(rookie(nfl_pick=UNDRAFTED))


def test_a_player_who_has_played_goes_by_his_last_three_seasons() -> None:
    before = PlayedSeason(85.0, 10, 17, "KC")
    found = played_terms(veteran(FULL, before, before), 6.0, placed=False)

    # 17 games at 10 points, half of the 10 at 8.5, a quarter of them again, and four at 6.
    level = (170 + 42.5 + 21.25 + ROOKIE_GAMES * 6) / (17 + 5 + 2.5 + ROOKIE_GAMES)
    share = (1 + 0.5 * 10 / 17) / 1.5
    assert found == [
        1.0,
        pytest.approx(math.log(level + 0.3)),
        pytest.approx(math.log(share + 0.15)),
        0.0,
        0.0,
        0.0,
    ]


def test_a_season_missed_counts_against_a_player_unless_he_was_not_in_the_nfl() -> None:
    share = 2
    second_year = replace(veteran(FULL), years=1)

    assert played_terms(second_year, 6.0, placed=False)[share] == pytest.approx(math.log(1.15))
    for years in (2, 5):
        missed = replace(veteran(FULL), years=years)
        assert played_terms(missed, 6.0, placed=False)[share] == pytest.approx(
            math.log(1 / 1.5 + 0.15)
        )


def test_age_past_27_no_team_and_a_new_team_are_terms_of_their_own() -> None:
    old = played_terms(veteran(FULL, age=31.0, team="GB"), 6.0, placed=False)
    unsigned = played_terms(veteran(FULL, team=None), 6.0, placed=False)

    assert old[3:] == [1.0, 0.0, 1.0]
    assert unsigned[3:] == [0.0, 1.0, 0.0]


@pytest.mark.parametrize(
    ("place", "terms"), [(1, [1.0, 0.0]), (2, [0.0, 1.0]), (3, [0.0, 0.0]), (None, [0.0, 0.0])]
)
def test_only_the_first_two_places_count(place: int | None, terms: list[float]) -> None:
    candidate = replace(veteran(FULL), place=place)

    assert played_terms(candidate, 6.0, placed=True)[-2:] == terms
    assert new_terms(rookie(place=place), placed=True)[-2:] == terms


def test_a_player_yet_to_play_goes_by_his_pick_and_whether_he_is_a_rookie() -> None:
    assert new_terms(rookie(nfl_pick=4), placed=False) == [1.0, 0.75, 0.0]
    assert new_terms(replace(rookie(nfl_pick=4), years=2), placed=False) == [1.0, 0.75, 1.0]


def test_a_season_below_nothing_counts_as_nothing() -> None:
    lost = PlayedSeason(-5.0, 4, 17, "KC")

    assert played_terms(veteran(lost), 6.0, placed=False)[1] == pytest.approx(math.log(3 + 0.3))


# Rows that say in their first term which of them was used.
PLAIN = PositionFit((math.log(6), 0.0), (math.log(8), *[0.0] * 5), (math.log(4), 0, 0))


def test_each_player_goes_by_the_rows_for_what_is_known_of_him() -> None:
    placed = replace(
        PLAIN, played_placed=(math.log(9), *[0.0] * 7), new_placed=(math.log(5), *[0.0] * 4)
    )
    first = replace(veteran(FULL), place=1)

    assert PLAIN.points(veteran(FULL)) == pytest.approx(8)
    assert PLAIN.points(rookie()) == pytest.approx(4)
    # A place is used where there are rows for one, and a player without one never is.
    assert PLAIN.points(first) == pytest.approx(8)
    assert PLAIN.points(rookie(place=1)) == pytest.approx(4)
    assert placed.points(first) == pytest.approx(9)
    assert placed.points(rookie(place=1)) == pytest.approx(5)
    assert placed.points(veteran(FULL)) == pytest.approx(8)
    assert placed.points(rookie()) == pytest.approx(4)


def test_what_a_player_adds_later_goes_by_the_starters_at_his_position() -> None:
    candidate = replace(veteran(FULL), age=30.0)
    level = math.log(10.3)

    assert later_terms(10.0, candidate, USUAL_STARTERS) == [
        1.0,
        pytest.approx(level),
        1.0,
        0.0,
        0.0,
        0.0,
    ]
    assert later_terms(10.0, rookie(), USUAL_STARTERS * 2)[3:] == [
        1.0,
        pytest.approx(math.log(2)),
        pytest.approx(math.log(2) * level),
    ]


def test_nothing_is_added_where_the_league_starts_nobody_at_the_position() -> None:
    later = ((1.0, *[0.0] * 5), (2.0, *[0.0] * 5))
    found = replace(PLAIN, later=later)

    assert found.added_later(10.0, rookie(), 20) == [
        pytest.approx(math.e),
        pytest.approx(math.e**2),
    ]
    assert found.added_later(10.0, rookie(), 0) == [0.0, 0.0]


def listed(
    order: int, points: float, *, position: str = "RB", team: str = "KC", hurt: bool = False
) -> Listed:
    return Listed(position, team, order, points, hurt=hurt)


def test_each_player_gets_a_place_of_his_own_on_his_team_s_chart() -> None:
    found = places(
        {
            "starter": listed(1, 12.0),
            # Two players can share a place, one for each formation. The better one goes first.
            "second": listed(2, 5.0),
            "third": listed(2, 3.0),
            "elsewhere": listed(4, 2.0, team="GB"),
            "receiver": listed(1, 14.0, position="WR"),
        }
    )

    assert found == {"starter": 1, "second": 2, "third": 3, "elsewhere": 1}


def test_a_chart_stands_as_it_is_until_it_is_asked_for_as_if_nobody_were_hurt() -> None:
    chart = {
        "starter": listed(1, 14.0),
        "second": listed(2, 5.0),
        "third": listed(3, 2.0),
        "fourth": listed(4, 4.0),
        "fifth": listed(5, 2.5),
        "star": listed(6, 9.0, hurt=True),
        "reserve": listed(7, 3.0, hurt=True),
        "last": listed(8, 1.0, hurt=True),
        "elsewhere": listed(1, 1.0, team="GB"),
    }

    assert list(places(chart).values()) == [1, 2, 3, 4, 5, 6, 7, 8, 1]
    # The reserve is forecast to outscore the third too, but not the fourth, who is behind the
    # third. He would push a better player down by going past them both.
    order = ["starter", "star", "second", "third", "fourth", "reserve", "fifth", "last"]
    assert places(chart, as_if_fit=True) == {
        **{key: place for place, key in enumerate(order, start=1)},
        "elsewhere": 1,
    }


def test_only_a_hurt_player_behind_a_lesser_one_is_moved_up() -> None:
    star, backup = listed(2, 16.0, hurt=True), listed(1, 6.0)

    assert places({"star": star, "backup": backup}, as_if_fit=True) == {"star": 1, "backup": 2}
    for unmoved in (
        replace(star, points=4.0),
        replace(star, points=6.0),
        replace(star, hurt=False),
    ):
        chart = {"star": unmoved, "backup": backup}
        assert places(chart, as_if_fit=True) == {"backup": 1, "star": 2}
    # One in front of a better player stays there: his team put him there itself.
    front = {
        "star": replace(star, order=1, points=4.0),
        "backup": listed(2, 6.0),
        "last": listed(3, 2.0),
    }
    assert places(front, as_if_fit=True) == {"star": 1, "backup": 2, "last": 3}


def test_there_are_rows_for_every_position_and_season() -> None:
    assert set(FITTED) == set(POSITIONS)
    for position, rows in FITTED.items():
        assert (len(rows.rookie_rate), len(rows.played), len(rows.new)) == (2, 6, 3)
        assert [len(row) for row in rows.later] == [6] * SEASONS_AHEAD
        placed = (rows.played_placed, rows.new_placed)
        lengths = [None if row is None else len(row) for row in placed]
        assert lengths == ([8, 5] if position in CHARTED else [None, None])


# What the script's own rows give a rookie taken tenth, and a player of 29 who scored 170 points
# in 17 games last season and 60 in 8 the one before, now with another team: with no place on the
# depth chart, first and second on it, and then in each later season where a league starts 24 at
# his position, for a forecast of 10 points a game.
PINNED = {
    "QB": (
        ((9.02, 13.06, 7.15), (33.8, 26.5, 28.2, 28.7, 32.3)),
        ((4.77, 8.58, 2.49), (18.2, 16.4, 14.4, 12.4, 10.4)),
    ),
    "RB": (
        ((12.63, 12.91, 10.84), (36.4, 36.3, 27.0, 21.3, 20.3)),
        ((5.11, 7.62, 5.71), (13.0, 7.6, 3.9, 1.5, 0.6)),
    ),
    "WR": (
        ((8.36, 8.36, 8.36), (20.6, 35.3, 27.2, 23.9, 13.3)),
        ((5.46, 5.46, 5.46), (8.4, 5.3, 3.2, 1.7, 0.7)),
    ),
    "TE": (
        ((7.63, 8.05, 5.96), (78.8, 73.9, 150.7, 108.2, 97.8)),
        ((5.57, 6.39, 4.70), (44.5, 32.7, 25.5, 20.6, 13.6)),
    ),
}


@pytest.mark.parametrize("position", POSITIONS)
def test_the_rows_give_what_the_script_s_do(position: str) -> None:
    before = PlayedSeason(60.0, 8, 17, "KC")
    players = (
        rookie(position, 10),
        Candidate(position, (FULL, before, None), nfl_pick=40, years=5, age=29.0, team="GB"),
    )

    for candidate, (points, later) in zip(players, PINNED[position], strict=True):
        said = [FITTED[position].points(replace(candidate, place=place)) for place in (None, 1, 2)]
        assert said == pytest.approx(points, abs=0.006)
        assert FITTED[position].added_later(10.0, candidate, 24) == pytest.approx(later, abs=0.06)


@pytest.mark.parametrize("position", POSITIONS)
def test_the_rows_say_what_anyone_would_of_two_players(position: str) -> None:
    rows = FITTED[position]
    first = replace(rookie(nfl_pick=1), position=position)
    good = replace(veteran(FULL, FULL, FULL), position=position)

    def points(candidate: Candidate) -> float:
        return rows.points(candidate)

    # An earlier pick, a better season, a team and a younger man are each worth more.
    assert (
        points(first) > points(replace(first, nfl_pick=40)) > points(replace(first, nfl_pick=200))
    )
    assert points(good) > points(replace(good, played=(replace(FULL, points=90.0), None, None)))
    assert points(good) > points(replace(good, team=None))
    assert points(good) > points(replace(good, age=33.0))
    # Nobody is forecast beyond what the best have done.
    assert 3 < points(good) < 25
    young, old = (sum(rows.added_later(12.0, replace(good, age=age), 24)) for age in (23.0, 32.0))
    assert young > old > 0


@pytest.mark.parametrize("position", CHARTED)
def test_the_rows_put_the_first_on_the_chart_before_the_second_and_the_third(
    position: str,
) -> None:
    rows = FITTED[position]
    for candidate in (rookie(), veteran(FULL, FULL)):
        found = [
            rows.points(replace(candidate, position=position, place=place)) for place in (1, 2, 3)
        ]
        assert found == sorted(found, reverse=True)
