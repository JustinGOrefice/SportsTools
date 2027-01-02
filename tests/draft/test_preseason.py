"""The values a draft held before its season is ranked by: who is forecast, in the league's own
scoring and starting slots, and what a dynasty league counts after the season. Every player and
league here is made up."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from sportstools.draft.forecast import (
    FITTED,
    ROOKIE_AGE,
    SEASONS_AHEAD,
    USUAL_AGE,
    Candidate,
    PlayedSeason,
)
from sportstools.draft.preseason import (
    Preseason,
    Unplayed,
    draft_season,
    preseason_values,
    unplayed,
)
from sportstools.projections.history import Drafted, PastSeasons, SeasonTotal
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from sportstools.projections.outlook import PlayerOutlook, Projector
from sportstools.sleeper.models import League, Player, User
from sportstools.values.curves import fitted_curves
from sportstools.values.worth import (
    Ended,
    Later,
    LeagueValues,
    PlayerValue,
    Replacement,
    later_value,
)
from sportstools.weekly import Week
from tests.fakes import FakeSleeper, game, league_json, log, user_json

SEASON = 2027
KICKOFF = datetime(2027, 9, 12, 17, tzinfo=UTC)
AUGUST = datetime(2027, 8, 25, tzinfo=UTC)
WEEKS = tuple(range(1, 18))
HALF_PPR = {"rush_yd": 0.1, "rush_td": 6, "rec": 0.5, "rec_yd": 0.1, "rec_td": 6}


def schedule(*, played: bool = False) -> Schedule:
    """Every week of the season. KC and DAL have their bye in week 5."""
    games: list[Game] = [
        game(
            week,
            home,
            away,
            season=SEASON,
            kickoff=KICKOFF + timedelta(weeks=week - 1),
            played=played and week == 1,
        )
        for week in range(1, 19)
        for home, away in (("KC", "DAL"), ("GB", "DET"))
        if (home, week) != ("KC", 5)
    ]
    return Schedule(games)


def player(player_id: str, position: str | None, **fields: Any) -> Player:
    row = {
        "player_id": player_id,
        "full_name": f"Player {player_id}",
        "position": position,
        "team": "GB",
        "years_exp": 4,
        "birth_date": "2001-09-01",
    }
    return Player.model_validate(row | fields)


def season_of(
    season: int = 2026, *, games: int = 17, team: str = "GB", **stats: float
) -> SeasonTotal:
    return SeasonTotal(season, team, games, stats)


def rushing(yards: float, season: int = 2026, **fields: Any) -> SeasonTotal:
    return season_of(season, rush_yd=yards, **fields)


def league(*slots: str, dynasty: bool = False, **scoring: float) -> League:
    settings = {"type": 2 if dynasty else 0, "playoff_week_start": 15, "playoff_teams": 6}
    return League.model_validate(
        league_json(
            season=str(SEASON),
            settings=settings,
            scoring_settings=HALF_PPR | scoring,
            roster_positions=[*(slots or ("RB",)), "BN"],
        )
    )


def projected(player_id: str, position: str, rate: float, team: str | None = "GB") -> PlayerValue:
    """A player as the league's own values have him."""
    outlook = PlayerOutlook(
        player_id, f"Player {player_id}", position=position, team=team, unsigned=team is None
    )
    return PlayerValue(outlook, rate * 17, 17, 0.0, rate)


def own_values(
    found: League, *others: PlayerValue, teams: int = 1, weeks: Sequence[int] = WEEKS, **more: Any
) -> LeagueValues:
    """The league's own values, which hold the forecast's place for its weeks, its teams and
    the positions it starts."""
    positions = {
        "FLEX": ("RB", "WR", "TE"),
        **{one: (one,) for one in ("QB", "RB", "WR", "TE", "K", "DEF", "LB")},
    }
    startable = {position for slot in found.roster_slots.starting for position in positions[slot]}
    levels = {position: Replacement(position, 0, 0.0) for position in startable}
    return LeagueValues(tuple(weeks), teams, tuple(others), levels, **more)


def context(
    players: Sequence[Player],
    totals: Mapping[str, Sequence[SeasonTotal]] | None = None,
    drafted: Mapping[str, Drafted] | None = None,
    **options: Any,
) -> Week:
    asked = PastSeasons(SEASON, totals or {}, drafted or {})
    games = options.pop("games", None) or schedule()
    return Week(
        FakeSleeper().client(),
        User.model_validate(user_json()),
        Projector(Dataset({}, {}, games)),
        {one.player_id: one for one in players},
        2026,
        18,
        options.pop("now", AUGUST),
        history=lambda season: asked if season == SEASON else PastSeasons(season),
        **options,
    )


def board(week: Week, found: League, values: LeagueValues | None = None) -> tuple[Any, Preseason]:
    """The board's values by player id, in their order, and what they rest on."""
    values, preseason = preseason_values(week, found, values or own_values(found))
    assert preseason is not None
    return {value.player_id: value for value in values.values}, preseason


def forecast(candidate: Candidate) -> float:
    return FITTED[candidate.position].points(candidate)


STAR = player("star", "RB")
SPARE = player("spare", "RB")
ROOKIE = player("rookie", "RB", years_exp=0, birth_date="2005-09-01")
THREE_SEASONS = [rushing(1700, season) for season in (2026, 2025, 2024)]
TOTALS = {"star": THREE_SEASONS, "spare": [rushing(300)]}
DRAFTED = {"rookie": Drafted(SEASON, 40)}


def test_a_rookie_is_ranked_among_the_veterans_by_his_nfl_pick() -> None:
    values, preseason = board(context([STAR, SPARE, ROOKIE], TOTALS, DRAFTED), league())

    assert list(values) == ["star", "rookie", "spare"]
    assert preseason == Preseason(SEASON, {"rookie": 40})
    rookie = values["rookie"]
    assert rookie.rate == pytest.approx(forecast(Candidate("RB", nfl_pick=40, age=22.0, team="GB")))
    # His team has no bye in the weeks counted. One player starts, so he is the replacement.
    assert (rookie.points, rookie.weeks) == (pytest.approx(rookie.rate * 17), 17)
    assert rookie.replacement == pytest.approx(rookie.points)
    assert values["spare"].value < rookie.value == 0 < values["star"].value
    assert rookie.later is None


def test_the_games_a_player_missed_go_into_his_forecast() -> None:
    hurt = context([STAR], {"star": [rushing(800, games=8)]})

    values, _ = board(hurt, league())

    did = PlayedSeason(80.0, 8, 17, "GB")
    candidate = Candidate("RB", (did, None, None), years=4, age=26.0, team="GB")
    assert values["star"].rate == pytest.approx(forecast(candidate), rel=1e-3)
    # As many points in every game of a season are worth more.
    whole, _ = board(context([STAR], {"star": [rushing(1700)]}), league())
    assert whole["star"].rate > values["star"].rate * 1.2


def test_once_the_season_s_first_game_kicks_off_the_league_s_own_values_rank() -> None:
    found = league()
    values = own_values(found, projected("star", "RB", 9.0))

    for week in (context([STAR], now=KICKOFF), context([STAR], games=schedule(played=True))):
        assert preseason_values(week, found, values) == (values, None)
    before, preseason = preseason_values(
        context([STAR], TOTALS, now=KICKOFF - timedelta(minutes=1)), found, values
    )
    assert preseason is not None
    assert before != values


def test_the_season_drafted_for_is_the_league_s_or_the_one_after_a_season_that_is_over() -> None:
    renewed = league()
    last = League.model_validate(league_json(season="2026"))
    ended = LeagueValues((), 1, (), {}, ended=Ended(2026, 18))

    assert draft_season(context([]), renewed, own_values(renewed)) == SEASON
    assert draft_season(context([]), last, ended) == SEASON
    assert draft_season(context([]), renewed, ended) == SEASON


def test_a_season_that_is_over_leaves_every_week_of_the_next_to_count() -> None:
    found = league(dynasty=True)
    ended = own_values(found, weeks=(), ended=Ended(2026, 18), counts_later=True)

    result, _ = preseason_values(context([STAR], TOTALS), found, ended)

    # The playoffs begin in week 15, with six teams.
    assert result.weeks == WEEKS
    assert result.ended is None


def test_a_bye_is_not_played_and_one_not_known_yet_costs_everyone_a_week() -> None:
    chief = player("chief", "RB", team="KC")
    players = [STAR, chief, player("free", "RB", team=None)]
    totals = {key: [rushing(900)] for key in ("star", "chief", "free")}

    values, preseason = board(context(players, totals), league())
    assert preseason.scheduled
    games = {key: value.points / value.rate for key, value in values.items()}
    assert games == {
        "star": pytest.approx(17),
        "chief": pytest.approx(16),
        "free": pytest.approx(16),
    }

    values, preseason = board(context(players, totals, games=Schedule([])), league())
    assert not preseason.scheduled
    assert [value.points / value.rate for value in values.values()] == [pytest.approx(16)] * 3


def test_the_weeks_count_what_the_league_s_own_values_count_them_for() -> None:
    found = league()
    values = own_values(found, weeks=(1, 2), weights={1: 1.0, 2: 0.5})

    result, _ = preseason_values(context([STAR], TOTALS), found, values)

    (star,) = result.values
    assert star.points == pytest.approx(star.rate * 1.5)
    # The board says so over its players.
    assert result.weights == values.weights


def test_the_board_says_where_the_weeks_count_in_full_for_want_of_the_matchups() -> None:
    found = league()
    values = replace(own_values(found, weeks=(1, 2)), unread_week=1)

    result, _ = preseason_values(context([STAR], TOTALS), found, values)

    assert result.unread_week == 1


def test_the_league_s_scoring_goes_in_by_what_it_paid_each_player() -> None:
    catcher, runner = player("catcher", "WR"), player("runner", "WR")
    rookie = player("rookie", "WR", years_exp=0)
    totals = {
        "catcher": [season_of(rec=120, rec_yd=1000)],
        "runner": [season_of(rec=40, rec_yd=1400)],
    }
    week = context([catcher, runner, rookie], totals, DRAFTED)

    half, _ = board(week, league("WR"))
    full, _ = board(week, league("WR", rec=1.0))

    # Both scored 160 at half a point a catch, and 220 and 180 at a full one.
    assert half["catcher"].rate == pytest.approx(half["runner"].rate)
    paid = {key: full[key].rate / half[key].rate for key in full}
    assert paid["rookie"] == pytest.approx(400 / 320)
    assert paid["catcher"] == pytest.approx((220 + 50 * 1.25) / 210)
    assert paid["runner"] == pytest.approx((180 + 50 * 1.25) / 210)


def test_receptions_paid_more_at_a_position_count_at_the_position_sleeper_gives() -> None:
    end = player("end", "TE")
    totals = {"end": [season_of(rec=80, rec_yd=800)]}

    plain, _ = board(context([end], totals), league("TE"))
    more, _ = board(context([end], totals), league("TE", bonus_rec_te=0.5))

    # 120 at half a point a catch, and 40 more.
    assert more["end"].rate / plain["end"].rate == pytest.approx(160 / 120)


def test_a_league_that_pays_nothing_for_what_a_position_does_gives_it_nothing() -> None:
    nothing = dict.fromkeys(HALF_PPR, 0.0)

    values, _ = board(context([STAR], TOTALS), league(dynasty=True, **nothing))

    assert (values["star"].points, values["star"].later) == (0.0, 0.0)
    # With no statistics at a position there is nothing to go by but half a point a catch.
    values, _ = board(context([ROOKIE], {}, DRAFTED), league(rec=1.0))
    assert values["rookie"].rate == pytest.approx(
        forecast(Candidate("RB", nfl_pick=40, age=22.0, team="GB"))
    )


def test_who_is_not_forecast() -> None:
    players = [
        STAR,
        # He has no team, and did not play last season.
        player("gone", "RB", team=None),
        # He has none either, and did.
        player("unsigned", "RB", team=None),
        # The league starts nobody at his position.
        player("passer", "QB"),
        player("lineman", "OL"),
        player("nobody", None),
    ]
    totals = TOTALS | {"gone": [rushing(1200, 2025)], "unsigned": [rushing(1200)]}

    values, _ = board(context(players, totals), league())

    assert set(values) == {"star", "unsigned"}
    assert values["unsigned"].outlook.unsigned
    assert values["unsigned"].rate < 3


def test_a_player_sleeper_still_gives_a_team_years_after_he_stopped_is_left_out() -> None:
    drafted = {"stopped": Drafted(2019, 1), "back": Drafted(2019, 1), "hurt": Drafted(2025, 9)}
    players = [
        player("stopped", "RB"),
        # Nothing says when he came into the NFL, so he may still play, and is no rookie.
        player("nameless", "RB", years_exp=None),
        # A team's chart has him.
        charted("back", 3),
        # He has missed his first two seasons.
        player("hurt", "RB"),
        player("long-known", "RB", years_exp=3),
    ]

    values, preseason = board(context(players, {}, drafted), league())

    assert set(values) == {"back", "hurt", "nameless"}
    assert preseason.rookies == {}


def test_a_rookie_nobody_drafted_and_one_whose_draft_is_not_known() -> None:
    unlisted = player("unlisted", "RB", years_exp=0)
    undrafted = player("undrafted", "RB", years_exp=0)
    second_year = player("second-year", "RB", years_exp=1)
    drafted = DRAFTED | {"undrafted": Drafted(SEASON, None), "second-year": Drafted(2026, 9)}

    values, preseason = board(
        context([ROOKIE, unlisted, undrafted, second_year], {}, drafted), league()
    )

    assert preseason.rookies == {"rookie": 40, "undrafted": None, "unlisted": None}
    assert preseason.unknown == {"unlisted"}
    assert values["unlisted"].rate == pytest.approx(values["undrafted"].rate)
    assert values["rookie"].rate > values["second-year"].rate


def test_the_last_pick_of_an_nfl_draft_is_no_undrafted_player() -> None:
    last = context([ROOKIE], {}, {"rookie": Drafted(SEASON, 262)})

    _, preseason = board(last, league())

    assert preseason.rookies == {"rookie": 262}


def test_an_age_comes_from_the_birthday_then_from_sleeper_then_from_the_average() -> None:
    old = {"birth_date": None, "age": 33}
    unknown = {"birth_date": None, "age": None}
    players = [
        player("born", "RB", birth_date=date(1994, 9, 1).isoformat()),
        player("said", "RB", **old),
        player("unknown", "RB", **unknown),
    ]

    values, _ = board(
        context(players, {key: [rushing(1200)] for key in ("born", "said", "unknown")}), league()
    )

    assert values["born"].rate == pytest.approx(values["said"].rate, rel=1e-3)
    assert values["unknown"].rate > values["said"].rate


def test_a_rookie_of_unknown_age_is_as_old_as_rookies_are() -> None:
    unknown: dict[str, Any] = {"birth_date": None, "age": None}
    young = player("young", "RB", years_exp=0, **unknown)
    veteran = player("veteran", "RB", **unknown)
    found = league(dynasty=True)

    result, _ = preseason_values(
        context([young, veteran], {"veteran": THREE_SEASONS}, {"young": Drafted(SEASON, 40)}),
        found,
        own_values(found),
    )

    starters = result.replacements["RB"].starters
    for value in result.values:
        years, age = (0, ROOKIE_AGE) if value.player_id == "young" else (4, USUAL_AGE)
        candidate = Candidate("RB", years=years, age=age, team="GB")
        added = FITTED["RB"].added_later(value.rate, candidate, starters)
        assert value.later == pytest.approx(sum(added))


def charted(player_id: str, order: int, position: str = "RB", **fields: Any) -> Player:
    return player(player_id, "RB", depth_chart_order=order, depth_chart_position=position, **fields)


def test_a_place_on_the_depth_chart_counts_at_the_player_s_own_position() -> None:
    totals = {key: [rushing(700)] for key in ("first", "second")}

    values, _ = board(context([charted("first", 1), charted("second", 2)], totals), league())
    assert values["first"].rate > values["second"].rate

    # Listed where he returns kicks, a player has no place among the running backs.
    values, _ = board(
        context([charted("first", 1, "KR"), charted("second", 2, "KR")], totals), league()
    )
    assert values["first"].rate == pytest.approx(values["second"].rate)


IN_ORDER = {
    "star": THREE_SEASONS,
    "second": [rushing(900)],
    "third": [rushing(500)],
    "last": [rushing(200)],
}


def chart_rates(
    order: Sequence[str], now: datetime, games: Schedule | None = None, **status: str
) -> dict[str, float]:
    """The points a game of the backs above with one team's chart in this order."""
    players = [
        charted(key, number, injury_status=status.get(key))
        for number, key in enumerate(order, start=1)
    ]
    values, _ = board(context(players, IN_ORDER, now=now, games=games), league())
    return {key: value.rate for key, value in values.items()}


# What a player who is ruled out as the season comes near keeps of his forecast, by his status.
KEEPS = {"Out": 0.54, "Doubtful": 0.54, "Sus": 0.54, "COV": 0.54} | dict.fromkeys(
    ("IR", "PUP", "NA", "DNR"), 0.29
)
# The first moment an injury counts.
NEAR = KICKOFF - timedelta(days=21)


@pytest.mark.parametrize(("status", "keeps"), KEEPS.items())
@pytest.mark.parametrize("hurt", ["star", "second"])
def test_near_the_season_a_hurt_player_keeps_a_share_of_what_he_would_score(
    hurt: str, status: str, keeps: float
) -> None:
    fit = [key for key in IN_ORDER if key != hurt]
    whole = chart_rates(list(IN_ORDER), NEAR)

    for now in (NEAR, AUGUST, KICKOFF - timedelta(minutes=1)):
        found = chart_rates([*fit, hurt], now, **{hurt: status})
        stands = chart_rates([*fit, hurt], now)
        # He goes by the place he would have if he were fit, not by the last one. The others go
        # by the chart as it stands, which lists them ahead of him.
        assert found == pytest.approx(stands | {hurt: keeps * whole[hurt]})
        assert found[fit[1]] > whole[fit[1]]


@pytest.mark.parametrize("position", ["QB", "RB", "WR", "TE"])
def test_a_hurt_player_on_no_chart_keeps_the_same_share(position: str) -> None:
    def rate(now: datetime, status: str | None) -> float:
        one = player("one", position, injury_status=status)
        week = context([one], {"one": [season_of(rec_yd=1200, rush_yd=300)]}, now=now)
        values, _ = board(week, league(position))
        found = values["one"].rate
        assert isinstance(found, float)
        return found

    whole = rate(AUGUST, None)

    assert whole > 0
    for status, keeps in KEEPS.items():
        assert rate(AUGUST, status) == pytest.approx(keeps * whole)
        assert rate(NEAR - timedelta(minutes=1), status) == pytest.approx(whole)
    # A player who may yet play loses nothing.
    assert rate(AUGUST, "Questionable") == pytest.approx(whole)


@pytest.mark.parametrize("hurt", ["star", "second"])
@pytest.mark.parametrize("status", KEEPS)
def test_before_the_last_weeks_everyone_counts_as_fit(hurt: str, status: str) -> None:
    moved = [*(key for key in IN_ORDER if key != hurt), hurt]
    early = NEAR - timedelta(minutes=1)

    # Neither he nor anyone whom the chart moved up gains or loses by his injury. Until the
    # schedule is out it is early too.
    for games in (None, Schedule([game(18, "KC", "DAL", season=2026, kickoff=AUGUST)])):
        found = chart_rates(moved, early, games, **{hurt: status})
        assert found == pytest.approx(chart_rates(list(IN_ORDER), early, games))


def test_a_hurt_kicker_or_defender_loses_nothing() -> None:
    found = league("RB", "K", "LB")
    others = [projected("kicker", "K", 9.0), projected("backer", "LB", 11.0)]

    fit, hurt = (
        board(
            context(
                [
                    STAR,
                    player("kicker", "K", injury_status=status),
                    player("backer", "LB", injury_status=status),
                ],
                TOTALS,
            ),
            found,
            own_values(found, *others),
        )[0]
        for status in (None, "IR")
    )

    for key in ("kicker", "backer"):
        assert hurt[key].rate == fit[key].rate


def test_a_player_who_may_yet_play_is_where_his_team_lists_him() -> None:
    order, early = ["second", "star", "third", "last"], KICKOFF - timedelta(days=90)

    # Sleeper moves nobody for being questionable, so he is second for some other reason.
    assert chart_rates(order, early, star="Questionable") == pytest.approx(
        chart_rates(order, early)
    )
    assert chart_rates(order, early, star="Out")["star"] > chart_rates(order, early)["star"]


def test_an_injury_moves_no_flex_slot_in_the_later_seasons() -> None:
    found = league("RB", "WR", "FLEX", dynasty=True)
    catching = {"first-wr": [season_of(rec_yd=1700)], "second-wr": [season_of(rec_yd=900)]}
    players = [
        charted("star", 2, injury_status="IR"),
        charted("second", 1),
        *(player(key, "WR") for key in catching),
    ]

    near, early = (
        preseason_values(context(players, IN_ORDER | catching, now=now), found, own_values(found))[
            0
        ]
        for now in (AUGUST, KICKOFF - timedelta(days=60))
    )

    # With the star on reserve a receiver takes the second back's slot, this season.
    assert (near.replacements["RB"].starters, near.replacements["WR"].starters) == (1, 2)
    assert (early.replacements["RB"].starters, early.replacements["WR"].starters) == (2, 1)
    later = {one.player_id: one.later for one in early.values if one.player_id != "star"}
    assert {
        one.player_id: one.later for one in near.values if one.player_id != "star"
    } == pytest.approx(later)


@pytest.mark.parametrize("status", ["Out", "Doubtful", "Sus", "COV"])
def test_an_injury_does_not_lower_what_the_later_seasons_add(status: str) -> None:
    found = league(dynasty=True)

    def star(order: int, **fields: Any) -> PlayerValue:
        players = [charted("star", order, **fields), charted("second", 3 - order)]
        values, _ = board(context(players, IN_ORDER), found, own_values(found, teams=1))
        value = values["star"]
        assert isinstance(value, PlayerValue)
        return value

    fit, hurt, benched = star(1), star(2, injury_status=status), star(2)

    assert hurt.rate == pytest.approx(0.54 * fit.rate)
    assert hurt.later == pytest.approx(fit.later)
    assert (benched.later or 0) < (fit.later or 0)


@pytest.mark.parametrize("status", ["IR", "PUP", "NA", "DNR"])
@pytest.mark.parametrize("pays", [1, 2])
@pytest.mark.parametrize(
    ("yards", "at_least", "at_most"), [(900, 4, 6), (1300, 6.5, 9.5), (2100, 10, 14)]
)
def test_what_a_player_on_reserve_adds_later_counts_by_how_good_he_is(
    status: str, pays: int, yards: int, at_least: float, at_most: float
) -> None:
    # A league that pays twice as much for everything has as many good players as any other.
    found = league("WR", dynasty=True, **{key: pays * paid for key, paid in HALF_PPR.items()})

    def catcher(now: datetime, status: str | None) -> PlayerValue:
        totals = {"one": [season_of(season, rec_yd=yards) for season in (2026, 2025, 2024)]}
        values, _ = board(
            context([player("one", "WR", injury_status=status)], totals, now=now), found
        )
        value = values["one"]
        assert isinstance(value, PlayerValue)
        return value

    fit, hurt = catcher(AUGUST, None), catcher(AUGUST, status)

    if_fit = fit.rate / pays
    assert at_least < if_fit < at_most
    counted = min(max((if_fit - 6) / 4, 0), 1)
    assert fit.later is not None
    assert fit.later > 0
    assert hurt.later == pytest.approx(counted * fit.later)
    # Until the season is near he counts as fit.
    assert catcher(NEAR - timedelta(minutes=1), status).later == pytest.approx(fit.later)


def test_how_good_a_player_on_reserve_is_does_not_go_by_what_his_league_pays() -> None:
    # Each of them scores 130 points a season at half a point a catch.
    totals = {
        "catches": [season_of(season, rec=140, rec_yd=600) for season in (2026, 2025, 2024)],
        "runs-deep": [season_of(season, rec=20, rec_yd=1200) for season in (2026, 2025, 2024)],
    }

    def later(key: str, status: str | None, a_catch: float) -> tuple[float, float]:
        """His points a game, and what he adds in the seasons after this one."""
        players = [
            player(one, "WR", injury_status=status if one == key else None) for one in totals
        ]
        values, _ = board(context(players, totals), league("WR", dynasty=True, rec=a_catch))
        return values[key].rate, values[key].later

    for key in totals:
        points, _ = later(key, None, 0.5)
        assert 6.5 < points < 9.5
        for a_catch in (0, 0.5, 1.5):
            paid, whole = later(key, None, a_catch)
            assert whole > 0
            assert (paid == pytest.approx(points)) == (a_catch == 0.5)
            assert later(key, "IR", a_catch)[1] == pytest.approx((points - 6) / 4 * whole)


def test_kickers_and_defences_go_by_the_projections_and_a_spare_one_goes_last() -> None:
    found = league("RB", "K", "DEF")
    others = [
        projected("k1", "K", 10.0),
        projected("k2", "K", 6.0),
        projected("d1", "DEF", 9.0),
        projected("d2", "DEF", 5.0),
        # The league's own values of the players the forecast has are not used.
        projected("star", "RB", 1.0),
    ]
    players = [STAR, SPARE, player("last", "RB")]

    values, _ = board(
        context(players, TOTALS | {"last": [rushing(20)]}), found, own_values(found, *others)
    )

    assert (values["k1"].rate, values["k2"].rate) == (10.0, 6.0)
    assert (values["d1"].rate, values["d2"].rate) == (9.0, 5.0)
    assert values["star"].rate > 5
    assert values["last"].value < values["k2"].value == 0
    assert list(values)[-2:] == ["d2", "k2"]
    assert set(list(values)[:3]) == {"star", "d1", "k1"}


def test_a_league_that_starts_every_kicker_values_them_against_the_last_of_them() -> None:
    found = league("RB", "K", "DEF")
    others = [
        *(projected(f"k{number}", "K", 10.0 - number) for number in range(2)),
        *(projected(f"d{number}", "DEF", 9.0 - number) for number in range(3)),
    ]

    values, _ = board(context([STAR], TOTALS), found, own_values(found, *others, teams=2))

    # Two teams start both kickers, so the worse one is what the better is set against. One of
    # the three defences is left over, as ever.
    assert values["k0"].value == pytest.approx((values["k0"].rate - values["k1"].rate) * 17)
    assert values["k1"].value == 0
    assert values["d0"].value == pytest.approx(2 * 17)
    assert list(values)[-1] == "k1"


def test_kickers_and_defenders_with_no_nfl_team_stay_on_a_dynasty_board() -> None:
    found = league("RB", "K", "LB", dynasty=True)
    others = [
        projected("signed", "LB", 9.0),
        projected("free", "LB", 11.0, team=None),
        projected("kicker", "K", 8.0, team=None),
    ]

    values, _ = board(context([STAR], TOTALS), found, own_values(found, *others))

    assert set(values) == {"star", "signed", "free", "kicker"}
    assert values["free"].outlook.unsigned
    # As if he had a team, but for a week off, since nobody knows when his bye would be.
    assert values["free"].points == pytest.approx(11 * 16)
    assert values["free"].value > 0


def test_a_league_with_no_kicker_valued_has_none_on_its_board() -> None:
    values, _ = board(context([STAR], TOTALS), league("RB", "K"))

    assert list(values) == ["star"]


def test_a_dynasty_league_counts_the_seasons_after_this_one_for_everyone() -> None:
    old = player("old", "RB", birth_date="1995-09-01")
    players = [STAR, old, SPARE, ROOKIE]
    totals = TOTALS | {"old": THREE_SEASONS}

    redraft, _ = board(context(players, totals, DRAFTED), league())
    dynasty, preseason = board(context(players, totals, DRAFTED), league(dynasty=True))

    assert preseason.rookies == {"rookie": 40}
    # The older of two backs who did the same adds less, and a rookie more than he does.
    assert dynasty["star"].later > dynasty["old"].later > 0
    assert dynasty["rookie"].later > dynasty["old"].later
    assert dynasty["star"].total == pytest.approx(dynasty["star"].value + dynasty["star"].later)
    # This season counts nothing, not less, for a player who would not start in it.
    assert redraft["spare"].value < 0 == dynasty["spare"].value
    assert dynasty["spare"].replacement == dynasty["spare"].points


def test_a_dynasty_board_is_in_the_order_of_the_total() -> None:
    young = player("young", "RB", birth_date="2004-09-01")
    old = player("old", "RB", birth_date="1998-09-01")
    others = [player(f"other-{number}", "RB") for number in range(30)]
    totals = {
        "young": [rushing(1450, season) for season in (2026, 2025, 2024)],
        "old": THREE_SEASONS,
        **{one.player_id: [rushing(300)] for one in others},
    }
    found = league("RB", "RB", dynasty=True)

    values, _ = board(context([old, young, *others], totals), found, own_values(found, teams=12))

    # The older one is worth more this season, and the younger one in all.
    assert values["old"].value > values["young"].value > 0
    assert values["young"].total > values["old"].total
    assert list(values)[:2] == ["young", "old"]


def test_a_player_with_a_little_to_add_later_goes_by_that_and_not_by_this_season() -> None:
    starters = [player(f"starter-{number}", "RB") for number in range(12)]
    young = player("young", "RB", birth_date="2005-09-01", years_exp=1)
    old = player("old", "RB", birth_date="1993-09-01", years_exp=12)
    totals = {
        **{one.player_id: THREE_SEASONS for one in starters},
        "young": [rushing(1000)],
        "old": THREE_SEASONS,
    }
    found = league("RB", dynasty=True)

    values, _ = board(context([old, young, *starters], totals), found, own_values(found, teams=12))

    # Neither would start this season, and the older one comes the nearer to it.
    assert values["young"].points < values["old"].points < values["starter-1"].points
    assert values["young"].value == values["old"].value == 0
    assert values["old"].total < 5 < values["young"].total < 8
    assert list(values)[-2:] == ["young", "old"]


def test_defenders_nobody_would_start_are_not_after_everyone_with_a_point_to_add() -> None:
    found = league("RB", "LB", "DEF", dynasty=True)
    others = [
        *(projected(key, "LB", rate) for key, rate in (("a", 8.0), ("b", 9.0), ("starter", 12.0))),
        # The one just short of a starting place comes last by name.
        projected("z", "LB", 10.0),
        *(projected(key, "DEF", rate) for key, rate in (("d1", 9.0), ("d2", 5.0), ("d3", 6.0))),
    ]
    second = player("second", "RB")
    spare = [player(f"spare-{number}", "RB") for number in range(3)]
    totals = TOTALS | {"second": THREE_SEASONS} | {one.player_id: [rushing(20)] for one in spare}

    result, _ = preseason_values(
        context([STAR, second, *spare], totals), found, own_values(found, *others)
    )

    totalled = {one.player_id: one.total for one in result.values}
    assert all(0 < totalled[one.player_id] < 5 for one in spare)
    assert totalled["a"] == totalled["b"] == totalled["z"] == 0
    order = list(totalled)
    # Each defender by his points, before the backs with next to nothing to add. The defences
    # nobody would start are last, by their points too.
    assert [one for one in order if one in {"z", "b", "a"}] == ["z", "b", "a"]
    assert order[-5:] == ["spare-0", "spare-1", "spare-2", "d3", "d2"]


@pytest.mark.parametrize(("cap", "counted"), [(None, SEASONS_AHEAD), (2, 2), (9, SEASONS_AHEAD)])
def test_as_many_seasons_count_as_the_fit_was_checked_on_or_as_asked(
    cap: int | None, counted: int
) -> None:
    found = league(dynasty=True)

    result, _ = preseason_values(context([STAR], TOTALS, later_cap=cap), found, own_values(found))

    (star,) = result.values
    level = result.replacements["RB"]
    assert (result.counts_later, result.later_cap) == (True, counted)
    candidate = Candidate("RB", years=4, age=26.0, team="GB")
    added = FITTED["RB"].added_later(star.rate, candidate, level.starters)
    assert star.later == pytest.approx(sum(added[:counted]), rel=1e-3)


def test_no_season_after_this_one_counts_when_none_is_asked_for() -> None:
    found = league(dynasty=True)

    result, _ = preseason_values(context([STAR], TOTALS, later_cap=0), found, own_values(found))

    assert (result.counts_later, result.later_cap) == (False, None)


@pytest.mark.parametrize(("cap", "counted"), [(None, SEASONS_AHEAD), (2, 2)])
def test_a_dynasty_league_s_defenders_go_by_the_age_curves(cap: int | None, counted: int) -> None:
    found = league("RB", "LB", dynasty=True)
    others = [projected(key, "LB", rate) for key, rate in (("young", 18.0), ("ageless", 11.0))]
    players = [
        STAR,
        player("young", "LB", birth_date="2003-09-01"),
        player("ageless", "LB", birth_date=None, age=None),
    ]

    values, _ = board(context(players, TOTALS, later_cap=cap), found, own_values(found, *others))

    # The other one is the replacement player, whose 17 weeks count 16 for a bye not known.
    replacement = 11.0 * 17 / 16
    later = Later(SEASON, {}, fitted_curves(), counted)
    worth = later_value(18.0, 24, fitted_curves()["LB"], replacement, later)
    assert values["young"].later == pytest.approx(worth.points)
    # With no age there is nothing to say how long he has left.
    assert values["ageless"].later is None


def opened(
    players: Sequence[Player],
    totals: Mapping[str, Sequence[SeasonTotal]] | None = None,
    drafted: Mapping[str, Drafted] | None = None,
    logs: Mapping[str, Sequence[GameLog]] | None = None,
) -> Week:
    """Just after the season's first kickoff, with the games in `logs` in the statistics."""
    week = context(players, totals, drafted, now=KICKOFF + timedelta(hours=1))
    data = Dataset(logs or {}, dict.fromkeys(logs or {}, "RB"), schedule())
    return replace(week, season=SEASON, week=1, projector=Projector(data))


def playing(candidate: Candidate) -> float:
    """What a player forecast so scores in a game he plays."""
    *_, availability = fitted_curves()[candidate.position].step(int(candidate.age) - 1)
    return forecast(candidate) / availability


def test_a_player_with_no_game_goes_by_the_forecast_until_his_team_s_first_is_in() -> None:
    missed = {"missed": [rushing(1500, 2025), rushing(1500, 2024)]}
    drafted = DRAFTED | {"stopped": Drafted(2019, 1)}
    players = [
        ROOKIE,
        player("unlisted", "RB", years_exp=0, team="KC"),
        # He played last season, and his projection goes by it.
        STAR,
        player("missed", "RB"),
        # The statistics have a game of DET's, and nothing of his.
        player("benched", "RB", years_exp=0, team="DET"),
        # Nobody has signed him, so he has no game to come.
        player("unsigned", "RB", years_exp=0, team=None),
        player("kicker", "K", years_exp=0),
        # The league starts no receiver.
        player("receiver", "WR", years_exp=0),
        player("stopped", "RB"),
    ]
    logs = {
        "star": [log(17, "GB", "DET", rush_yd=90.0)],
        "other": [log(1, "DET", "GB", season=SEASON, rush_yd=90.0)],
    }

    found = unplayed(opened(players, missed, drafted, logs), league("RB", "K"))

    assert set(found.rates) == {"rookie", "unlisted", "missed"}
    assert found.rookies == {"rookie": 40, "unlisted": None}
    assert found.unknown == {"unlisted"}
    # What he is forecast a team game has the games he will miss in it, and the values have not.
    rookie = Candidate("RB", nfl_pick=40, age=22.0, team="GB")
    assert found.rates["rookie"] == pytest.approx(playing(rookie))
    assert found.rates["rookie"] > forecast(rookie) * 1.15


@pytest.mark.parametrize("position", ["RB", "WR", "TE"])
def test_the_forecast_of_a_steady_player_comes_to_what_he_scores_in_a_game(position: str) -> None:
    """He scored 15 a game in 14 of the 17 games of each season, which is how many such players
    play. His forecast a team game is well under that, for the games he missed, and the values'
    projection of him is about it."""
    steady = [season_of(season, games=14, rec_yd=15 * 140.0) for season in (2026, 2025, 2024)]
    one = player("steady", position)

    found = unplayed(opened([one], {"steady": steady}), league(position))

    before, _ = board(context([one], {"steady": steady}), league(position))
    assert before["steady"].rate < 15 * 0.85
    assert found.rates["steady"] == pytest.approx(15, rel=0.12)


@pytest.mark.parametrize("status", ["Out", "IR"])
def test_a_hurt_player_with_no_game_goes_by_what_he_scores_when_fit(status: str) -> None:
    """The values take off the weeks he misses."""
    hurt = ROOKIE.model_copy(update={"injury_status": status})

    found = unplayed(opened([hurt], {}, DRAFTED), league())

    assert found.rates == unplayed(opened([ROOKIE], {}, DRAFTED), league()).rates


def test_nobody_goes_by_it_among_the_league_s_values_before_the_season() -> None:
    week = opened([ROOKIE], {}, DRAFTED)

    assert unplayed(replace(week, now=KICKOFF - timedelta(minutes=1)), league()) == Unplayed()
    assert unplayed(week, league()) != Unplayed()
