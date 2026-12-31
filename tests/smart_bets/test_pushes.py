"""The chance of a push on a whole-number line, from made-up past results."""

import random
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.odds.consensus import fair_chances
from sportstools.odds.models import Event, Outcome
from sportstools.odds.the_odds_api import NFL
from sportstools.projections.nflverse import NflverseError
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import (
    FIRST_SEASON,
    GamePushes,
    LazyPushes,
    PastGame,
    PushChance,
    PushChances,
    load_push_chances,
    measured,
    past_games,
    season_of,
    whole,
)
from tests.promos.builders import KnownPushes, alternate_spreads, book, event, spread, total


def home_favourite(line: float, margin: int, season: int = 2020) -> PastGame:
    """A made-up game: the home team favoured by `line`, winning by `margin`."""
    return PastGame(season, line, margin, None, 40)


def closed_total(line: float, points: int, season: int = 2020) -> PastGame:
    return PastGame(season, None, 3, line, points)


def test_a_whole_number_is_a_line_a_result_can_land_on() -> None:
    assert whole(3.0)
    assert whole(-7.0)
    assert whole(0.0)
    assert not whole(3.5)
    assert not whole(None)
    assert not whole(float("nan"))


def test_a_spread_pushes_when_the_favourite_wins_by_exactly_the_line() -> None:
    games = [
        home_favourite(3.0, 3),
        home_favourite(3.0, 7),
        # The away team was favoured by 3 and won by 3: home margin -3.
        home_favourite(-3.0, -3),
        # The underdog won by 3, which is not a push on the favourite's line.
        home_favourite(3.0, -3),
    ]

    found = PushChances(games, min_games=4).spread(-3.0)

    assert found == PushChance(0.5, 4, 0.0, 2020, 2020)
    # The underdog's side of the line pushes on the same result.
    assert PushChances(games, min_games=4).spread(3.0) == found


def test_a_spread_of_zero_pushes_on_a_tie() -> None:
    games = [
        PastGame(2020, 0.0, 0, None, 40),
        PastGame(2020, 0.0, 3, None, 40),
        PastGame(2020, -1.0, 0, None, 40),
        PastGame(2020, 6.0, 0, None, 40),
        PastGame(2020, None, 0, None, 40),
    ]

    found = PushChances(games, min_games=3).spread(0.0)

    assert found is not None
    assert (found.probability, found.games, found.reach) == (pytest.approx(2 / 3), 3, 1.0)


def test_the_nearest_games_are_taken_and_a_tie_at_the_last_one_is_kept_whole() -> None:
    games = [
        home_favourite(7.0, 7),
        home_favourite(7.0, 3),
        # Two games half a point out: both are kept, though only one is needed for three.
        home_favourite(6.5, 7),
        home_favourite(7.5, 10),
        # Further out, and not needed.
        home_favourite(10.0, 7, season=2016),
        # A game with no favourite says nothing about a favourite's margin.
        home_favourite(0.0, 7),
    ]

    found = PushChances(games, min_games=3).spread(7.0)

    assert found == PushChance(0.5, 4, 0.5, 2020, 2020)


def test_a_line_with_few_games_near_it_reaches_further_out_and_says_so() -> None:
    games = [home_favourite(3.0, 3, season=2017), home_favourite(14.0, 14, season=2024)]

    found = PushChances(games, min_games=10).spread(14.0)

    assert found == PushChance(0.5, 2, 11.0, 2017, 2024)


# Ten made-up games closed at 7 by how the favourite's side ended, and ten closed at 3.
CLOSED_AT_SEVEN = [home_favourite(7.0, margin) for margin in (-7, -3, -3, 0, 3, 7, 7, 10, 14, 21)]
CLOSED_AT_THREE = [home_favourite(3.0, margin) for margin in (3, 3, 3, 3, 3, 7, 7, -3, 10, -10)]


@pytest.mark.parametrize(
    ("own", "point", "probability", "favourite_by"),
    [
        # An underdog of 7 that gives 3 must win by 3, and one that gives 7 by 7.
        (7.0, -3.0, 0.2, -3),
        (7.0, -7.0, 0.1, -7),
        # The favourite's side of the first of those lines, taking 3.
        (-7.0, 3.0, 0.2, -3),
        # A favourite of 7 that gives 3 must win by 3, and the underdog then takes 3.
        (-7.0, -3.0, 0.1, 3),
        (7.0, 3.0, 0.1, 3),
        (-7.0, -10.0, 0.1, 10),
        # Either side of a spread of 0 pushes on a tie.
        (7.0, 0.0, 0.1, 0),
        (-7.0, 0.0, 0.1, 0),
        # No game ended so.
        (-7.0, -6.0, 0.0, 6),
    ],
)
def test_an_alternate_spread_counts_the_games_closed_at_its_game_s_own(
    own: float, point: float, probability: float, favourite_by: int
) -> None:
    chances = PushChances([*CLOSED_AT_SEVEN, *CLOSED_AT_THREE], min_games=10)

    found = chances.spread(point, own)

    assert found == PushChance(
        probability, 10, 0.0, 2020, 2020, spread=7.0, favourite_by=favourite_by
    )


def test_an_away_favourite_s_games_count_by_its_own_margin() -> None:
    # The away team was favoured by 7: it won by 3, and lost by 3.
    games = [home_favourite(-7.0, -3), home_favourite(-7.0, 3)]
    chances = PushChances([*games, home_favourite(-7.0, 3)], min_games=1)

    favourite, underdog = chances.spread(-3.0, -7.0), chances.spread(-3.0, 7.0)

    assert favourite is not None
    assert underdog is not None
    assert favourite.probability == pytest.approx(1 / 3)
    assert underdog.probability == pytest.approx(2 / 3)


def test_the_games_nearest_to_an_own_spread_between_numbers_say_how_far_out_they_went() -> None:
    # Two books at 6.5 and two at 7 leave the middle one at 6.75.
    games = [home_favourite(6.5, 3), home_favourite(7.0, 7), home_favourite(7.5, 3)]

    found = PushChances(games, min_games=2).spread(-3.0, -6.75)

    assert found == PushChance(0.5, 2, 0.25, 2020, 2020, spread=6.75, favourite_by=3)


def test_a_game_with_no_favourite_counts_half_the_games_either_team_won_by_the_line() -> None:
    games = [
        home_favourite(0.0, 3),
        home_favourite(0.0, 0),
        home_favourite(1.0, -3),
        home_favourite(-1.0, -7),
    ]
    chances = PushChances(games, min_games=4)

    by_three, other_side = chances.spread(-3.0, 0.0), chances.spread(3.0, 0.0)
    tie = chances.spread(0.0, 0.0)

    # Two of the four ended with a team winning by 3, and either was as likely to be this one.
    assert by_three == PushChance(0.25, 4, 1.0, 2020, 2020, spread=0.0, favourite_by=3)
    assert other_side == by_three
    # Every tie is a push, whichever team the bet is on.
    assert tie == PushChance(0.25, 4, 1.0, 2020, 2020)


def made_up_seasons(count: int = 1500) -> list[PastGame]:
    """Made-up games closed at whole and half spreads up to 16, some with no favourite."""
    # Not for security: the seed only makes the made-up results repeatable.
    rng = random.Random(3)  # noqa: S311
    games = []
    for n in range(count):
        line = rng.choice([1, -1]) * rng.randint(0, 32) / 2
        games.append(PastGame(2015 + n % 12, line, round(rng.gauss(line, 13)), None, 40))
    return games


def by_the_number(games: list[PastGame], point: float, min_games: int) -> PushChance:
    """The chance as it was counted before 2026-12-31, by the line's own number alone, worked
    out here on its own."""
    line = abs(point)
    rows = []
    for game in games:
        assert game.spread is not None
        if line == 0:
            rows.append((abs(game.spread), game.margin == 0, game.season))
        elif game.spread != 0:
            favourite = game.margin if game.spread > 0 else -game.margin
            rows.append((abs(abs(game.spread) - line), favourite == line, game.season))
    cut = sorted(away for away, _, _ in rows)[min_games - 1]
    kept = [row for row in rows if row[0] <= cut]
    seasons = [season for _, _, season in kept]
    share = sum(landed for _, landed, _ in kept) / len(kept)
    return PushChance(share, len(kept), cut, min(seasons), max(seasons))


def test_a_line_at_its_game_s_own_spread_has_the_chance_its_number_always_had() -> None:
    games = made_up_seasons()
    chances = PushChances(games, min_games=100)
    lines = [float(point) for point in range(-16, 17)]

    own = [chances.spread(point, point) for point in lines]
    # A game whose own spread is not known goes by the line's number too.
    unknown = [chances.spread(point) for point in lines]

    before = [by_the_number(games, point, 100) for point in lines]
    assert own == before
    assert unknown == before


def test_both_sides_of_every_line_have_the_same_chance() -> None:
    chances = PushChances(made_up_seasons(), min_games=100)
    lazy = LazyPushes(lambda: chances)
    pairs = [(float(point), own / 2) for point in range(-16, 17) for own in range(-30, 31)]

    sides = [chances.spread(point, own) for point, own in pairs]
    others = [chances.spread(-point, -own) for point, own in pairs]
    kept = [lazy.chance(NFL, "spreads", point, own) for point, own in pairs]

    assert None not in sides
    assert sides == others
    assert kept == sides


def test_the_games_nearest_to_an_own_spread_are_chosen_once_for_all_its_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chosen: list[float] = []
    usual = PushChances._margins

    def counting(chances: PushChances, gives: float) -> list[tuple[float, int, int]]:
        chosen.append(gives)
        return usual(chances, gives)

    monkeypatch.setattr(PushChances, "_margins", counting)
    chances = PushChances([*CLOSED_AT_SEVEN, *CLOSED_AT_THREE], min_games=10)

    # Every line of two games, each from both of its sides.
    for own in (7.0, -7.0, 3.0, -3.0):
        for point in range(-14, 15):
            chances.spread(point, own)

    assert chosen == [7.0, 3.0]


def test_a_total_pushes_when_the_points_land_on_it() -> None:
    games = [closed_total(44.0, 44), closed_total(44.0, 41), closed_total(43.5, 44)]

    found = PushChances(games, min_games=2).total(44.0)

    assert found == PushChance(0.5, 2, 0.0, 2020, 2020)


def test_a_line_that_cannot_land_or_has_no_games_has_no_chance() -> None:
    chances = PushChances([home_favourite(3.0, 3)], min_games=1)

    assert chances.spread(3.5) is None
    assert chances.total(44.5) is None
    # No game had a closing total.
    assert chances.total(44.0) is None
    assert PushChances([]).spread(3.0) is None


def test_the_chance_is_for_the_nfl_s_spreads_and_totals_alone() -> None:
    chances = PushChances([home_favourite(3.0, 3), closed_total(44.0, 44)], min_games=1)

    assert chances.chance(NFL, "spreads", -3.0) == chances.spread(3.0)
    assert chances.chance(NFL, "totals", 44.0) == chances.total(44.0)
    assert chances.chance(NFL, "h2h", None) is None
    assert chances.chance(NFL, "player_receptions", 5.0) is None
    assert chances.chance("basketball_nba", "spreads", -3.0) is None


def test_a_chance_rests_on_at_least_one_game() -> None:
    with pytest.raises(ValueError, match="at least one game"):
        PushChances([], min_games=0)


def test_the_season_is_the_one_being_played_or_the_last_one() -> None:
    assert season_of(date(2026, 12, 17)) == 2026
    assert season_of(date(2026, 9, 1)) == 2026
    assert season_of(date(2027, 2, 1)) == 2026


def test_only_finished_games_are_taken_from_the_schedule() -> None:
    rows: list[dict[str, Any]] = [
        {"season": 2020, "home_score": 24, "away_score": 21, "spread_line": 3.0, "total_line": 45},
        {
            "season": 2020,
            "home_score": 20,
            "away_score": 20,
            "spread_line": None,
            "total_line": None,
        },
        # Not played yet.
        {"season": 2026, "home_score": None, "away_score": None, "spread_line": 3.0},
        {"season": None, "home_score": 3, "away_score": 0},
    ]

    assert past_games(rows) == [
        PastGame(2020, 3.0, 3, 45.0, 45),
        PastGame(2020, None, 0, None, 40),
    ]


class FakeFrame:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, *columns: Any) -> FakeFrame:
        return self

    def iter_rows(self, *, named: bool) -> list[dict[str, Any]]:
        return self.rows


class FakeNflreadpy:
    """Stands in for `nflreadpy`, with two made-up games, and records the seasons asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, error: Exception | None = None) -> None:
        self.asked: list[list[int]] = []
        self.error = error
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.load_schedules = self.load_schedules  # type: ignore[attr-defined]
        config.update_config = lambda **_: None  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def load_schedules(self, seasons: list[int]) -> FakeFrame:
        self.asked.append(seasons)
        if self.error is not None:
            raise self.error
        return FakeFrame(
            [
                {"season": 2025, "home_score": 27, "away_score": 24, "spread_line": 3.0},
                {"season": 2025, "home_score": 20, "away_score": 13, "spread_line": 3.0},
            ]
        )


def test_the_results_are_read_from_nflverse_once_and_then_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeNflreadpy(monkeypatch)
    cache = MemoryCache()

    first = load_push_chances(tmp_path, cache, date(2026, 12, 17))
    again = load_push_chances(tmp_path, cache, date(2026, 12, 17))

    assert fake.asked == [list(range(FIRST_SEASON, 2027))]
    assert first.games == again.games
    assert again.spread(3.0) == PushChance(0.5, 2, 0.0, 2025, 2025)


def test_a_cache_in_another_shape_is_read_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeNflreadpy(monkeypatch)
    cache = MemoryCache()
    cache.set(f"nflverse-pushes:{FIRST_SEASON}-2026", {"version": 1, "games": [[1, 2]]})

    load_push_chances(tmp_path, cache, date(2026, 12, 17))

    assert len(fake.asked) == 1


def test_a_failed_read_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeNflreadpy(monkeypatch, error=ConnectionError("offline"))

    with pytest.raises(NflverseError, match="offline"):
        load_push_chances(tmp_path, MemoryCache(), date(2026, 12, 17))


def test_the_results_are_read_only_for_a_line_that_can_push_and_only_once() -> None:
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        return PushChances([home_favourite(3.0, 3)], min_games=1)

    lazy = LazyPushes(load)

    assert lazy.chance(NFL, "spreads", -3.5) is None
    assert lazy.chance(NFL, "h2h", None) is None
    assert lazy.chance("basketball_nba", "spreads", -3.0) is None
    assert lazy.chance(NFL, "player_receptions", 5.0) is None
    assert loads == []
    assert lazy.chance(NFL, "spreads", -3.0) == PushChance(1.0, 1, 0.0, 2020, 2020)
    assert lazy.chance(NFL, "spreads", 3.0) is not None
    assert loads == [1]
    assert lazy.error is None


def test_each_lines_chance_is_worked_out_once() -> None:
    asked: list[tuple[str, float | None, float | None]] = []

    class Counting(PushChances):
        def chance(
            self, sport: str, market: str, point: float | None, own: float | None = None
        ) -> PushChance | None:
            asked.append((market, point, own))
            return super().chance(sport, market, point, own)

    lazy = LazyPushes(lambda: Counting([home_favourite(3.0, 3), closed_total(3.0, 44)]))

    found = [lazy.chance(NFL, "spreads", point) for point in (-3.0, 3.0, -3.0, 7.0)]
    total = lazy.chance(NFL, "totals", 3.0)

    # Both sides of a spread are one line, and a total at the same number is another.
    assert asked == [("spreads", -3.0, None), ("spreads", 7.0, None), ("totals", 3.0, None)]
    assert found[0] == found[1] == found[2] == PushChance(1.0, 1, 0.0, 2020, 2020)
    assert found[3] is not None
    assert total == PushChance(0.0, 1, 0.0, 2020, 2020)


def test_a_line_is_worked_out_again_for_another_game_s_own_spread() -> None:
    asked: list[tuple[float | None, float | None]] = []

    class Counting(PushChances):
        def chance(
            self, sport: str, market: str, point: float | None, own: float | None = None
        ) -> PushChance | None:
            asked.append((point, own))
            return super().chance(sport, market, point, own)

    lazy = LazyPushes(lambda: Counting([*CLOSED_AT_SEVEN, *CLOSED_AT_THREE], min_games=10))
    lines = [(-3.0, 7.0), (3.0, -7.0), (-3.0, -7.0), (-3.0, -3.0), (3.0, 3.0), (-3.0, None)]

    found = [lazy.chance(NFL, "spreads", point, own) for point, own in lines]

    # The other side of a line is the same line, and so is one at the game's own spread and
    # one whose game's own is not known.
    assert asked == [(-3.0, 7.0), (-3.0, -7.0), (-3.0, -3.0)]
    chances = [None if each is None else each.probability for each in found]
    assert chances == [0.2, 0.2, 0.1, 0.5, 0.5, 0.5]


def asked_of(game: Event, *lines: tuple[str, str, float]) -> list[tuple[str, float | None]]:
    """The market and the own spread asked by for each line of a game: its market, its side
    and its number."""
    known = KnownPushes({})
    pushes = GamePushes(known, fair_chances([game]))
    for market, name, point in lines:
        pushes.chance(game, market, Outcome(name, 1.9, point))
    return [(market, own) for _, market, _, own in known.asked]


def test_every_spread_of_a_game_goes_by_the_one_the_books_have_in_the_middle() -> None:
    game = event(
        book("fanduel", spread(-110, -110, -7.0), alternate_spreads((3.0, -320, 250))),
        book("draftkings", spread(-110, -110, -6.5)),
        book("pinnacle", spread(-110, -110, -7.0)),
    )

    asked = asked_of(
        game,
        ("spreads", "Home Team", -7.0),
        ("spreads", "Away Team", 7.0),
        ("alternate_spreads", "Home Team", 3.0),
        ("alternate_spreads", "Away Team", -3.0),
    )

    assert asked == [("spreads", -7.0), ("spreads", 7.0), ("spreads", -7.0), ("spreads", 7.0)]


def test_a_total_and_a_spread_no_price_places_are_asked_by_their_numbers_alone() -> None:
    placed = event(book("fanduel", spread(-110, -110, -7.0), total(-110, -110, 44.0)))
    # The one spread read is far from even, so the game's own is not known.
    unplaced = event(book("fanduel", alternate_spreads((-10.0, 400, -600))))

    of_a_total = asked_of(placed, ("totals", "Over", 44.0), ("spreads", "Another Team", -7.0))
    far = asked_of(unplaced, ("alternate_spreads", "Home Team", -10.0))

    assert of_a_total == [("totals", None), ("spreads", None)]
    assert far == [("spreads", None)]


def test_a_line_whose_chance_is_not_known_is_worked_out_once_too() -> None:
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        return PushChances([])

    lazy = LazyPushes(load)
    found = [lazy.chance(NFL, "spreads", 3.0) for _ in range(2)]

    assert found == [None, None]
    assert loads == [1]


@pytest.mark.parametrize(
    ("sport", "market", "point", "expected"),
    [
        (NFL, "spreads", -3.0, True),
        (NFL, "totals", 44.0, True),
        (NFL, "totals", 44.5, False),
        (NFL, "h2h", None, False),
        (NFL, "player_receptions", 5.0, False),
        ("basketball_nba", "spreads", -3.0, False),
    ],
)
def test_a_push_is_measured_for_the_nfl_s_whole_number_spreads_and_totals(
    sport: str, market: str, point: float | None, expected: bool
) -> None:
    found = measured(sport, market, point)

    assert found is expected


def test_a_failed_read_is_kept_and_not_tried_again() -> None:
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        raise NflverseError("Could not load nflverse's results: offline")

    lazy = LazyPushes(load)

    assert lazy.chance(NFL, "totals", 44.0) is None
    assert lazy.chance(NFL, "spreads", 3.0) is None
    assert loads == [1]
    assert lazy.error == "Could not load nflverse's results: offline"
    assert not lazy.counted


def test_it_says_whether_any_line_was_given_a_chance() -> None:
    lazy = LazyPushes(lambda: PushChances([home_favourite(3.0, 3)]))

    before = lazy.counted
    unknown, after_unknown = lazy.chance(NFL, "totals", 44.0), lazy.counted
    known, after_known = lazy.chance(NFL, "spreads", 3.0), lazy.counted

    assert unknown is None
    assert known is not None
    assert (before, after_unknown, after_known) == (False, False, True)
