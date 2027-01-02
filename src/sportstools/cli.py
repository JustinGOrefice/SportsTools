"""Command-line entry point."""

import argparse
import io
import math
import os
import re
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import TextIO

from sportstools import __version__
from sportstools.api.command import (
    add_password_command,
    add_serve_command,
    run_password,
    run_serve,
)
from sportstools.backtest.command import add_backtest_command, run_backtest
from sportstools.backup.command import add_backup_command, run_backup
from sportstools.bets import commands as bets
from sportstools.bets.log import read_log
from sportstools.bets.models import BetsError
from sportstools.bets.watch import Watch
from sportstools.betting import (
    ReadCost,
    SmartBetChoices,
    check_typed,
    named,
    pairs_props,
    players_from,
    promo_report,
    read_cost,
    rules_standing,
    smart_bet_report,
    smart_read_cost,
    split_promotions,
    stake_plan,
    typed_cost,
)
from sportstools.betting import check_same_game as same_game_price
from sportstools.clock import current_time
from sportstools.config import Settings, load_settings
from sportstools.draft.follow import (
    ALL_OVER,
    NOTHING_TO_FOLLOW,
    VALUES_RETRY,
    WATCH_SECONDS,
    DraftReport,
    draft_reports,
    read_again,
    same_projections,
    values_again,
    values_due,
)
from sportstools.draft.follow import DEFAULT_TOP as DRAFT_TOP
from sportstools.draft.forecast import SEASONS_AHEAD
from sportstools.draft.report import changed_leagues, render_boards
from sportstools.draft.report import render_text as render_draft
from sportstools.exposure.report import render_text as render_exposure
from sportstools.lineup import alerts
from sportstools.lineup.alerts import GameWeek
from sportstools.lineup.matchup_report import render_text as render_matchups
from sportstools.lineup.playoffs_report import render_text as render_playoffs
from sportstools.lineup.report import Report, describe, render_html, render_text
from sportstools.odds import OddsError, OddsSource, TheOddsApiClient, estimate_check, futures_check
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.metered import MeteredSource
from sportstools.odds.models import (
    FEATURED_MARKETS,
    SPORT_WIDE_MARKETS,
    ListsCompetitions,
    owner_books,
)
from sportstools.odds.pa_markets import MarketsListError, load_pa_markets
from sportstools.odds.the_odds_api import NFL, KeepsPrices
from sportstools.places import COMMANDS
from sportstools.projections.history import PastSeasons, load_past_seasons
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import (
    ATTRIBUTION,
    NflverseError,
    load_dataset,
    load_schedule,
)
from sportstools.projections.outlook import QUESTIONABLE_NOTE, PlayerOutlook, Projector
from sportstools.projections.sources import (
    DEFAULT_SOURCE,
    SOURCES,
    UnknownSourceError,
    build_source,
    source_factory,
)
from sportstools.promos.models import PENNSYLVANIA, PromoFileError
from sportstools.promos.players import Players
from sportstools.promos.prune import prune_promotions
from sportstools.promos.report import (
    DEFAULT_MAX_GAME_CREDITS,
    PromoReport,
    check_lines,
    how_to_log,
    log_command,
    over_the_cap,
    render_cost,
    render_list,
)
from sportstools.promos.report import render_text as render_promos
from sportstools.push.command import (
    add_alerts_commands,
    add_digest_command,
    run_push_key,
    show_digest,
    watch_alerts,
    watch_digest,
)
from sportstools.review.command import ReadWorths, add_review_command, run_review
from sportstools.review.season import Past, past_weeks
from sportstools.review.today import LeagueWorths
from sportstools.services import CLOSES, Recorder, after_look
from sportstools.sleeper import SleeperClient, SleeperError
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.command import add_refresh_command, run_refresh
from sportstools.sleeper.lineup import (
    LeagueLineup,
    LineupPlayer,
    fetch_leagues,
    fetch_lineups,
    select_leagues,
)
from sportstools.sleeper.models import League, NflState, User
from sportstools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MAX_STAKE_SHARE,
    DEFAULT_MIN_EDGE,
)
from sportstools.smart_bets.pushes import LazyPushes, PushChances, load_push_chances
from sportstools.smart_bets.report import over_the_cap as smart_over_the_cap
from sportstools.smart_bets.report import render_cost as render_smart_cost
from sportstools.smart_bets.report import render_text as render_smart_bets
from sportstools.smart_bets.typed_price import OPTIONS as CHECK_OPTIONS
from sportstools.smart_bets.typed_price import Typed, TypedPriceError, typed_bet
from sportstools.smart_bets.typed_report import cost_line as typed_cost_line
from sportstools.smart_bets.typed_report import render_text as render_typed
from sportstools.trades.analysis import TradeError
from sportstools.trades.report import render_text as render_trade
from sportstools.values.curves import FITTED_SEASONS
from sportstools.values.fit import FIRST_SEASON, last_finished_season, load_fit, render_fit
from sportstools.values.report import DEFAULT_TOP
from sportstools.values.report import render_text as render_values
from sportstools.waivers import report as waiver_report
from sportstools.waivers.report import WaiverReport
from sportstools.waivers.targets import WaiverAdvice
from sportstools.weekly import (
    LAST_WEEK,
    NO_CALENDAR,
    Offseason,
    Parts,
    PastWeek,
    ReadSchedule,
    Week,
    WeekNow,
    between,
    exposure,
    first_week,
    lineup_alerts,
    matchup_chances,
    no_leagues_yet,
    offseason,
    places,
    player_values,
    review_week,
    review_worths,
    roster_outlooks,
    start_sit,
    team_trade,
    title_chances,
    waiver_notes,
    waiver_targets,
    week_now,
    week_over,
)

if sys.platform == "win32":
    import ctypes
    import msvcrt

SLOT_WIDTH = 12
NAME_WIDTH = 44

# The commands that look from the week it is now, and so take no --week.
THIS_WEEK_ONLY = {"playoffs", "digest"}

# The commands that go on between seasons for a dynasty league, counting the seasons to come.
COUNT_LATER = {"values", "trade", "waivers", "draft"}

# The commands that read Sleeper and look at no week that is still to come.
NO_WEEK = {"leagues", "lineup", "review"}

PROJECTION_NOTES = (
    "Points are the expected score under each league's own rules, if the player plays.\n"
    "+/- is how far projections of that size have typically missed (one standard deviation).\n"
    "Both are estimates. `sportstools backtest` checks them against past seasons, counting "
    "only players who went on to play, with each game's betting line as it stood near kickoff.\n"
    f"{QUESTIONABLE_NOTE}"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sportstools",
        description="A personal fantasy football and sports betting assistant.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--username", help="Sleeper username (default: SLEEPER_USERNAME from the environment)"
    )
    shared.add_argument("--season", help="season, such as 2026 (default: the current one)")
    shared.add_argument(
        "--refresh",
        action="store_true",
        help="fetch again from Sleeper, except the player list, which is kept for a day",
    )

    one_league = argparse.ArgumentParser(add_help=False)
    one_league.add_argument(
        "--league", help="only the league with this id, or with this in its name"
    )

    commands.add_parser("leagues", parents=[shared], help="list your Sleeper leagues")
    commands.add_parser(
        "lineup",
        parents=[shared, one_league],
        help="show your current lineup and bench in each league",
    )
    projections = commands.add_parser(
        "projections",
        parents=[shared, one_league],
        help="show projected points for your players under each league's scoring",
    )
    start_sit = commands.add_parser(
        "start-sit",
        parents=[shared, one_league],
        help="recommend who to start in each league, with a confidence for each call",
    )
    waivers = commands.add_parser(
        "waivers",
        parents=[shared, one_league],
        help="rank the free agents worth picking up in each league, as moves made together, "
        "with who to drop where the roster is full, or who to move to an open reserve spot",
    )
    values = commands.add_parser(
        "values",
        parents=[shared, one_league],
        help="each player's value for the rest of the season, and in a dynasty league the "
        "next seasons: expected points above a replacement player, under each league's "
        "scoring, slots and size",
    )
    values.add_argument(
        "--top",
        type=whole_number,
        default=DEFAULT_TOP,
        metavar="N",
        help="how many of each league's most valuable players to list (default: %(default)s)",
    )
    trade = commands.add_parser(
        "trade",
        parents=[shared, one_league],
        help="what a trade you name does for your team and for the other team in it: the "
        "points it adds to each team's lineups for the rest of the season, and in a dynasty "
        "league after it",
    )
    trade.add_argument(
        "--give",
        action="append",
        required=True,
        metavar="NAME",
        help="a player of yours to trade away, by name, part of a name or Sleeper id, or in a "
        'dynasty league a rookie pick: "2027 1st", "2027 1st from TEAM" for one that began with '
        'another team, or "2027 1.03" to count it as the 3rd pick of round 1. Give it once for '
        "each",
    )
    trade.add_argument(
        "--get",
        action="append",
        required=True,
        metavar="NAME",
        help="a player or a rookie pick to get, named as for --give. Give it once for each; they "
        "must all be on one team",
    )
    draft = commands.add_parser(
        "draft",
        parents=[shared, one_league],
        help="follow your leagues' snake and linear drafts that are not over: whose pick it is, "
        "your next pick, and the best players still there, by a forecast until the season "
        "begins and by each league's values after that, with what each adds to your lineup",
    )
    draft.add_argument(
        "--top",
        type=whole_number,
        default=DRAFT_TOP,
        metavar="N",
        help="how many of the players still there to list in each draft (default: %(default)s)",
    )
    draft.add_argument(
        "--watch",
        action="store_true",
        help=f"read each draft again every {WATCH_SECONDS:.0f} seconds and show it again when a "
        "pick is made or a value listed changes, until every draft is over or you press Ctrl+C. "
        "The values are worked out again every hour and after each kickoff",
    )
    # It looks from the week it is now.
    draft.set_defaults(week=None)
    for dynasty in (waivers, values, trade, draft):
        # A draft before its season counts no more than the forecast goes on for.
        most = f"; before a season, {SEASONS_AHEAD}, which is the most" if dynasty is draft else ""
        dynasty.add_argument(
            "--seasons",
            type=whole_number,
            metavar="N",
            help="in a dynasty league, count at most N seasons after this one (default: as "
            f"many as each player is projected to play{most})",
        )
    age_curves = commands.add_parser(
        "age-curves",
        help="fit again from nflverse the age curves a dynasty league's values use, and print them",
    )
    age_curves.add_argument(
        "--first",
        type=int,
        default=FITTED_SEASONS[0],
        help="the first season to fit on (default: %(default)s)",
    )
    age_curves.add_argument(
        "--last",
        type=int,
        default=FITTED_SEASONS[1],
        help="the last season to fit on (default: %(default)s)",
    )
    add_alerts_commands(commands, [shared, one_league])
    matchups = commands.add_parser(
        "matchups",
        parents=[shared, one_league],
        help="the chance to win this week's matchup in each league, or the playoff round's "
        "when it lasts two weeks, as set and with the start/sit changes, or in a league that "
        "cuts the lowest score each week, the chance to survive the week's cut",
    )
    playoffs = commands.add_parser(
        "playoffs",
        parents=[shared, one_league],
        help="the chance to make the playoffs and to win the championship in each league, "
        "through its playoff bracket",
    )
    # It looks ahead from the week it is now: the weeks before are over.
    playoffs.set_defaults(week=None)
    digest = add_digest_command(commands, [shared, one_league])
    exposure_command = commands.add_parser(
        "exposure",
        parents=[shared, one_league],
        help="what rides on each NFL game this week, across your lineups, your opponents' "
        "and your open bets",
    )
    for weekly in (projections, start_sit, waivers, values, trade, matchups, exposure_command):
        weekly.add_argument(
            "--week", type=int, help="week to project, this one or a later one (default: this one)"
        )
    for weekly in (
        projections,
        start_sit,
        waivers,
        values,
        trade,
        matchups,
        playoffs,
        exposure_command,
        digest,
        draft,
    ):
        weekly.add_argument(
            "--source",
            choices=SOURCES,
            help="the projections to use for this run (default: SPORTSTOOLS_PROJECTIONS "
            f"from the environment, or {DEFAULT_SOURCE})",
        )
    for reporting in (start_sit, waivers):
        reporting.add_argument(
            "--html",
            type=Path,
            metavar="FILE",
            help="also write the start/sit calls and the waiver targets as one HTML page. It "
            "holds real league data, so keep it outside the repository or under reports/, "
            "which git ignores",
        )
    promos = commands.add_parser(
        "promos", help="recommend the best use of each sportsbook promotion you have entered"
    )
    promos.add_argument(
        "--file",
        type=Path,
        metavar="FILE",
        help="the promotions file (default: SPORTSTOOLS_PROMOS_FILE, or promos.toml)",
    )
    promos.add_argument(
        "--list",
        action="store_true",
        help="list the promotions in the file and stop, without reading any prices",
    )
    promos.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again, which costs credits, instead of reusing recent ones",
    )
    promos.add_argument(
        "--promotion",
        metavar="NAME",
        help="only the promotion with this name, as the promotions file gives it",
    )
    promos.add_argument(
        "--same-game",
        type=whole_number,
        metavar="N",
        help="with --promotion and --price: check the price the app offers for same-game "
        "parlay N of a parlay boost, as the report numbers them",
    )
    promos.add_argument(
        "--price",
        type=american_odds,
        metavar="ODDS",
        help="with --same-game: the price the app offers, in American odds, such as +250",
    )
    promos.add_argument(
        "--cost",
        action="store_true",
        help="say what reading the prices would cost and stop. It lists the games, which is "
        "free, and reads no prices",
    )
    promos.add_argument(
        "--max-credits",
        type=whole_number_or_zero,
        default=DEFAULT_MAX_GAME_CREDITS,
        metavar="N",
        help="the most the games read one at a time, for player props, alternate lines and "
        "boosted prices, may cost. A promotion's games setting names the games to read; "
        f"without it every game is. Past it nothing is read (default: {DEFAULT_MAX_GAME_CREDITS})",
    )
    add_review_command(commands, [shared, one_league])
    for add_command in (
        add_smart_bets_command,
        estimate_check.add_check_command,
        futures_check.add_futures_command,
        bets.add_parser,
        add_backtest_command,
        add_serve_command,
        add_password_command,
        add_backup_command,
        add_refresh_command,
    ):
        add_command(commands)
    return parser


def whole_number(text: str) -> int:
    """A count of one or more on the command line."""
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 1 or more")
    return number


def american_odds(text: str) -> float:
    """American odds on the command line, such as +250 or -120, as a decimal price."""
    try:
        return decimal_from_american(float(text))
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not American odds, such as +250 or -120"
        ) from None


def whole_number_or_zero(text: str) -> int:
    """A count of nought or more on the command line."""
    try:
        number = int(text)
    except ValueError:
        number = -1
    if number < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 0 or more")
    return number


# How the watch waits between looks at the bet log. Tests put a stand-in here.
pause = time.sleep


def pennsylvania_now() -> datetime:
    """The time now in Eastern time, which every command shows, as the owner's books do.

    It carries the zone and not a fixed offset, which would put a kickoff after a clock change
    an hour out.
    """
    return current_time().astimezone(PENNSYLVANIA)


def format_league(league: League) -> str:
    slots = league.roster_slots
    teams = f"{league.total_rosters} teams" if league.total_rosters else "teams unknown"
    return (
        f"{league.name} ({league.league_id}): {teams}, {league.status or 'status unknown'}\n"
        f"  Starting slots: {', '.join(slots.starting) or 'none'}; bench {slots.bench}\n"
        f"  Points per reception: {league.scoring.points_per_reception:g}"
    )


def format_player(player: LineupPlayer | None) -> str:
    return "(empty)" if player is None else describe(player)


def format_lineup(entry: LeagueLineup) -> str:
    """A team's lineup in a league, headed with its record. A league that cuts a team each
    week shows no record, as in the web app: the lowest score is cut each week, so wins and
    losses count for nothing there."""
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return f"{league.name} ({league.season})\n  You have no team in this league."
    heading = f"{league.name} ({league.season}): {lineup.team_name}"
    if not league.is_guillotine:
        heading += f", {lineup.wins}-{lineup.losses}"
        if lineup.ties:
            heading += f"-{lineup.ties}"
    lines = [heading]
    lines += [
        f"  {item.slot:<{SLOT_WIDTH}}{format_player(item.player)}" for item in lineup.starters
    ]
    for title, group in (
        ("Bench", lineup.bench),
        ("Reserve", lineup.reserve),
        ("Taxi", lineup.taxi),
    ):
        if group or title == "Bench":
            lines.append(f"  {title}")
            lines += [f"  {'':<{SLOT_WIDTH}}{format_player(player)}" for player in group]
    return "\n".join(lines)


def format_outlook(place: str, outlook: PlayerOutlook) -> str:
    player = LineupPlayer(
        outlook.player_id, outlook.name, outlook.position, outlook.team, outlook.injury_status
    )
    start = f"  {place:<{SLOT_WIDTH}}{format_player(player):<{NAME_WIDTH}}"
    if outlook.points is None or outlook.spread is None:
        why = "no NFL team" if outlook.teamless else "no projection"
        return start + ("bye" if outlook.bye else why)
    opponent = f"{'' if outlook.home else '@'}{outlook.opponent}"
    return f"{start}{opponent:<6}{outlook.points:>6.1f}{outlook.spread:>6.1f}{outlook.games:>7}"


def format_outlooks(entry: LeagueLineup, outlooks: Sequence[PlayerOutlook], week: int) -> str:
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return f"{league.name} ({league.season})\n  You have no team in this league."
    title = f"{league.name} ({league.season}), week {week}: {lineup.team_name}"
    if not outlooks:
        return f"{title}\n  This team has no players."
    spots = places(entry)
    # Highest projection first, then the players without one.
    ranked = sorted(
        outlooks, key=lambda outlook: (outlook.points is None, -(outlook.points or 0.0))
    )
    header = (
        f"  {'Now':<{SLOT_WIDTH}}{'Player':<{NAME_WIDTH}}"
        f"{'Opp':<6}{'Points':>6}{'+/-':>6}{'Games':>7}"
    )
    lines = [title, header]
    lines += [format_outlook(spots[outlook.player_id], outlook) for outlook in ranked]
    return "\n".join(lines)


def show_projections(context: Week, lineups: Sequence[LeagueLineup]) -> int:
    outlooks = [roster_outlooks(context, entry) for entry in lineups]
    sections = [
        format_outlooks(entry, team, context.week)
        for entry, team in zip(lineups, outlooks, strict=True)
    ]
    print("\n\n".join(sections))
    print("\n" + "\n".join((PROJECTION_NOTES, *context.season_notes, ATTRIBUTION)))
    return 0


def weekly_page(report: Report, waivers: WaiverReport) -> str:
    """One HTML page with each team's start/sit calls and, under them, its waiver targets."""
    teams = [
        replace(team, extra_html=_waivers_html(team.entry, found.entry, found.advice))
        if found.advice
        else team
        for team, found in zip(report.teams, waivers.teams, strict=True)
    ]
    page = replace(
        report,
        teams=teams,
        title="Start/sit and waiver report",
        extra_notes=waivers.notes,
    )
    return render_html(page)


def _waivers_html(entry: LeagueLineup, shown: LeagueLineup, advice: WaiverAdvice) -> str:
    """A team's waiver targets, under its lineup. Those of the league it was renewed as, once
    its championship is over, name that league."""
    league = shown.league
    renewed = league.league_id != entry.league.league_id
    return waiver_report.html_section(league, advice, renewed=renewed)


def write_page(path: Path, report: Report, waivers: WaiverReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(weekly_page(report, waivers), encoding="utf-8")
    print(f"\nWrote the report to {path}")


def show_week(
    command: str, context: Week, lineups: Sequence[LeagueLineup], html: Path | None
) -> int:
    """Print the start/sit calls or the waiver targets, and write the HTML page if asked."""
    if command == "waivers":
        waivers = waiver_targets(context, lineups, COMMANDS)
        print(waiver_report.render_text(waivers))
        if html is not None:
            write_page(html, start_sit(context, lineups, COMMANDS), waivers)
        return 0
    report = start_sit(context, lineups, COMMANDS)
    print(render_text(report))
    if html is not None:
        write_page(html, report, waiver_targets(context, lineups, COMMANDS))
    return 0


@dataclass(frozen=True)
class ChosenWeek:
    """The week a command looks at, and the first week of its season that is not over."""

    season: int
    week: int
    first: int
    # Whether the season has yet to begin.
    ahead: bool = False


def say_over(over: PastWeek) -> int:
    """Print why a week or a season is not looked at, and the command that looks back at it."""
    print(f"error: {over.reason} {over.review}", file=sys.stderr)
    return 1


def chosen_week(
    args: argparse.Namespace, now: WeekNow | PastWeek, season: int
) -> ChosenWeek | None:
    """The week asked for, or this one. None, with an error printed, for a week that is over."""
    first = first_week(now, season)
    week: int = args.week or first
    over = week_over(now, season, week)
    if over is not None:
        say_over(over)
        return None
    ahead = isinstance(now, WeekNow) and now.ahead and season == now.season
    return ChosenWeek(season, week, first, ahead)


def has_games(args: argparse.Namespace, schedule: Schedule, chosen: ChosenWeek) -> bool:
    """Whether the week looked at has games. An error is printed when it has none."""
    season, week = chosen.season, chosen.week
    if schedule.has_games(season, week):
        return True
    # Another week is offered only where one would work, and to a command that takes one: the
    # playoffs and digest commands look from the week it is now.
    others = any(schedule.has_games(season, w) for w in range(chosen.first, LAST_WEEK + 1))
    offer = others and args.command not in THIS_WEEK_ONLY
    hint = " Pass --week to choose another." if offer else ""
    print(
        f"error: the schedule has no regular-season games in week {week} of {season}.{hint}",
        file=sys.stderr,
    )
    return False


def show_alerts(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    schedule: Schedule,
    chosen: ChosenWeek,
) -> int:
    """The alerts on each lineup as it is set. They need the schedule and no projections."""
    if not has_games(args, schedule, chosen):
        return 1
    context = GameWeek(
        schedule, chosen.season, chosen.week, pennsylvania_now(), current=chosen.first
    )
    report = lineup_alerts(client, user, context, lineups)
    print(alerts.render_text(report))
    return 0


def show_exposure(context: Week, lineups: Sequence[LeagueLineup], settings: Settings) -> int:
    """What rides on each game, with the open bets in the log when there is one."""
    try:
        log = read_log(settings.bets_file, missing_ok=True)
    except BetsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(render_exposure(exposure(context, lineups, log)))
    return 0


def run_week(
    args: argparse.Namespace, context: Week, lineups: Sequence[LeagueLineup], settings: Settings
) -> int:
    """The commands that look at one week, from projections to the digest."""
    if args.command == "projections":
        return show_projections(context, lineups)
    if args.command == "exposure":
        return show_exposure(context, lineups, settings)
    if args.command == "digest":
        return show_digest(args, context, lineups, settings, clock=pennsylvania_now)
    if args.command == "trade":
        return show_trade(context, lineups[0], args.give, args.get)
    # The commands that print one report and nothing more.
    printed: dict[str, Callable[[], str]] = {
        "matchups": lambda: render_matchups(matchup_chances(context, lineups)),
        "playoffs": lambda: render_playoffs(title_chances(context, lineups)),
        "values": lambda: render_values(player_values(context, lineups, args.top)),
    }
    if args.command in printed:
        print(printed[args.command]())
        return 0
    return show_week(args.command, context, lineups, args.html)


def show_trade(context: Week, entry: LeagueLineup, give: Sequence[str], get: Sequence[str]) -> int:
    """What a trade does for both teams in it, or why it cannot be looked at."""
    try:
        report = team_trade(context, entry, give, get)
    except TradeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(render_trade(report))
    return 0


def one_league_only(command: str, leagues: Sequence[League]) -> str | None:
    """Why a command that looks at one league cannot run on these, or None when it can."""
    if command != "trade" or len(leagues) == 1:
        return None
    names = ", ".join(league.name for league in leagues)
    return (
        "a trade is in one league. Pass --league with its id, or a part of its name that no "
        f"other league has, among: {names}."
    )


def show_leagues(user: User, season: str, leagues: Sequence[League]) -> int:
    print(f"{user.name}'s NFL leagues in {season}:\n")
    print("\n\n".join(format_league(league) for league in leagues))
    return 0


def dataset_parts(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    user: User,
    lineups: Sequence[LeagueLineup],
    dataset: Dataset,
    chosen: ChosenWeek,
) -> Parts | int:
    """What `weekly_parts` gives a command that looks at one week, which needs nflverse's schedule
    or statistics."""
    if args.command == "alerts":
        return show_alerts(args, client, user, lineups, dataset.schedule, chosen)
    if not has_games(args, dataset.schedule, chosen):
        return 1
    return [(week_context(args, client, settings, user, dataset, chosen), lineups)]


def week_context(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    user: User,
    dataset: Dataset,
    chosen: ChosenWeek,
    *,
    over: bool = False,
) -> Week:
    """What a command that looks at one week shares. `over` says that no week of the season
    is left."""
    source = build_source(args.source or settings.projection_source, dataset)
    return Week(
        client,
        user,
        Projector(dataset, source=source).in_week(chosen.season, chosen.first),
        client.players(),
        chosen.season,
        chosen.week,
        pennsylvania_now(),
        status_max_age=settings.status_max_age,
        later_cap=getattr(args, "seasons", None),
        over=over,
        ahead=chosen.ahead,
        history=past_reader(settings),
        current=chosen.first,
    )


def past_reader(settings: Settings) -> Callable[[int], PastSeasons]:
    """Reads the seasons before one, for a draft held before it, once for every league."""
    folder = settings.cache_dir
    return cache(lambda season: load_past_seasons(season, folder / "nflverse", FileCache(folder)))


def week_heading(state: NflState, schedule: ReadSchedule) -> str:
    """The first line of `lineup`: the week it is, or that the regular season is over."""
    try:
        now = week_now(state, schedule)
    except NflverseError:
        # A lineup needs nothing of nflverse's, so it is shown without the week.
        return "The NFL is between seasons"
    if isinstance(now, PastWeek):
        return f"The {now.season} regular season is over"
    week = now.week if now.ahead else state.display_week or now.week
    return f"Week {week} of the {now.season} season"


def schedule_reader(settings: Settings, dataset: Dataset | None) -> ReadSchedule:
    """Reads a season's schedule without its statistics. `dataset` is for tests."""

    def read(season: int) -> Schedule:
        if dataset is not None:
            return dataset.schedule
        cache_dir = settings.cache_dir
        return load_schedule(season, cache_dir / "nflverse", FileCache(cache_dir))

    return read


def read_dataset(settings: Settings, dataset: Dataset | None, season: int) -> Dataset:
    """A season's schedule and statistics, and the season's before. `dataset` is for tests."""
    if dataset is not None:
        return dataset
    cache_dir = settings.cache_dir
    return load_dataset([season - 1, season], cache_dir / "nflverse", FileCache(cache_dir))


def say_no_leagues(user: User, season: str) -> int:
    print(f"{user.name} has no NFL leagues in {season}.")
    return 0


def run(
    args: argparse.Namespace, client: SleeperClient, settings: Settings, dataset: Dataset | None
) -> int:
    username = args.username or settings.sleeper_username
    if not username:
        print(
            "error: no Sleeper username. Pass --username or set SLEEPER_USERNAME in .env.",
            file=sys.stderr,
        )
        return 2
    if args.command not in NO_WEEK:
        return run_weekly(args, client, settings, dataset, username)
    user, season, leagues = fetch_leagues(client, username, args.season)
    if not leagues:
        return say_no_leagues(user, season)
    if args.command == "leagues":
        return show_leagues(user, season, leagues)
    lineups = fetch_lineups(client, user, select_leagues(leagues, args.league))
    if args.command == "lineup":
        print(f"{week_heading(client.state(), schedule_reader(settings, dataset))}\n")
        print("\n\n".join(format_lineup(entry) for entry in lineups))
        return 0
    year = int(season)
    source = args.source or settings.projection_source
    past = past_weeks(read_dataset(settings, dataset, year), year, source, args.week)
    worths = review_worths_reader(args, client, settings, user, past, dataset)
    return run_review(args, client, user, lineups, past, worths=worths)


def review_worths_reader(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    user: User,
    past: Past,
    dataset: Dataset | None,
) -> ReadWorths:
    """What reads each league's worth today for the draft and trade reviews.

    Only the season under way has one, or the one just over until the next begins: it is
    read from the projections of the week it is, as the values are. It is read only when a
    review asks for it.
    """

    def read(lineups: Sequence[LeagueLineup]) -> LeagueWorths:
        try:
            now = week_now(client.state(), schedule_reader(settings, dataset))
        except NflverseError:
            return dict.fromkeys((entry.league.league_id for entry in lineups), NO_CALENDAR)
        found = review_week(now, past.season)
        if isinstance(found, str):
            return dict.fromkeys((entry.league.league_id for entry in lineups), found)
        chosen = ChosenWeek(past.season, found.week, found.week)
        context = week_context(args, client, settings, user, past.dataset, chosen, over=found.over)
        return review_worths(context, lineups)

    return read


def run_weekly(
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    username: str,
) -> int:
    """The commands that look at one week, this one or a later one."""

    def read() -> Parts | int:
        return weekly_parts(args, client, settings, dataset, username)

    parts = read()
    if isinstance(parts, int):
        return parts
    if args.command == "draft":
        return show_draft(args, client, parts, read)
    if len(parts) > 1:
        return show_offseason(args, parts)
    context, lineups = parts[0]
    return run_week(args, context, lineups, settings)


def weekly_parts(
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    username: str,
) -> Parts | int:
    """The leagues that a command looking at one week is asked for, with the week that it is, read
    from the start. An exit code when there is nothing more to show: for the alerts, which need no
    projections and are printed here, and where there is no week or league to look at, once why has
    been printed."""
    # The calendar is read before the leagues and the statistics: once a season is over,
    # what is said of it needs none of the next one's, which may not be there yet.
    now = week_now(client.state(), schedule_reader(settings, dataset))
    # A week or a season asked for is looked at as any other command does, and so is the page
    # `--html` writes, which has the start/sit calls.
    asked = args.week is not None or args.season is not None or getattr(args, "html", None)
    if args.command in COUNT_LATER and between(now) and not asked:
        user = client.user(username)
        leagues = offseason(client, user, now)
        if leagues.kept:
            return offseason_parts(args, client, settings, dataset, user, leagues)
    if isinstance(now, PastWeek) and args.season is None:
        return say_over(now)
    return one_week_parts(args, client, settings, dataset, username, now)


def one_week_parts(  # noqa: PLR0913, PLR0917 - what `weekly_parts` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    username: str,
    now: WeekNow | PastWeek,
) -> Parts | int:
    """What `weekly_parts` gives for one week, in the season asked for or the one it is."""
    user, season, leagues = fetch_leagues(client, username, args.season or str(now.season))
    if not leagues:
        before = no_leagues_yet(now, user) if season == str(now.season) else None
        return say_no_leagues(user, season) if before is None else say_over(before)
    chosen = select_leagues(leagues, args.league)
    if (reason := one_league_only(args.command, chosen)) is not None:
        print(f"error: {reason}", file=sys.stderr)
        return 2
    year = int(season)
    week = chosen_week(args, now, year)
    if week is None:
        return 1
    # Between seasons the next one can be asked for by name. Its schedule says whether it has
    # a week to look at yet, before its statistics, which it has none of.
    read_schedule = schedule_reader(settings, dataset)
    if isinstance(now, PastWeek) and not has_games(args, read_schedule(year), week):
        return 1
    lineups = fetch_lineups(client, user, chosen)
    found = read_dataset(settings, dataset, year)
    return dataset_parts(args, client, settings, user, lineups, found, week)


def run_age_curves(args: argparse.Namespace, settings: Settings) -> int:
    """The age-curves command. It needs no Sleeper account."""
    if not FIRST_SEASON <= args.first < args.last:
        print(
            f"error: --first must be {FIRST_SEASON} or later, and before --last.",
            file=sys.stderr,
        )
        return 2
    finished = last_finished_season(pennsylvania_now().date())
    if args.last > finished:
        print(
            f"error: --last must be {finished} or earlier: the {finished + 1} regular season "
            "is not over.",
            file=sys.stderr,
        )
        return 2
    try:
        found = load_fit(args.first, args.last, settings.cache_dir / "nflverse")
    except NflverseError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(render_fit(found, args.first, args.last))
    print("\nPlayer statistics and birth dates: nflverse (CC BY 4.0).")
    return 0


def run_promos(
    args: argparse.Namespace,
    settings: Settings,
    odds: OddsSource | None,
    pushes: PushChances | None = None,
) -> int:
    """The promos command. It needs no Sleeper account, and no API key until prices are read.

    `pushes` is for tests, as it is for `run_smart_bets`.
    """
    if problem := check_promo_arguments(args):
        print(f"error: {problem}", file=sys.stderr)
        return 2
    now = pennsylvania_now()
    try:
        # A promotion whose time has passed is taken out of the file as it is read.
        pruned = prune_promotions(args.file or settings.promos_file, now)
        if args.list:
            print(render_list(pruned.promotions, now, pruned.removed))
            return 0
        active, expired = split_promotions(pruned.promotions, now)
        every = active
        if args.promotion is not None:
            active = named(active, args.promotion)
        if not active:
            print(render_promos(PromoReport(now, [], expired, removed=pruned.removed)))
            return 0
        rules = rules_standing(settings, now)
        offered = load_pa_markets(settings.markets_file)
        with odds_source(settings, odds, args.refresh) as source:
            # Listing the games is free, so the cost is known before a credit is spent.
            # Prices kept from the last ten minutes are reused at no cost, so they are left
            # out of the cost and the cap.
            kept = source.kept() if isinstance(source, KeepsPrices) else None
            cost = read_cost(active, source, now, offered, kept)
            read_for = None
            if args.same_game is not None and kept is not None and cost.total:
                # The report that printed this check's command read for every promotion, and
                # one that names fewer markets reads apart. Where that report's prices are
                # kept, the check reuses them at no cost, and numbers the parlays it did.
                every_cost = read_cost(every, source, now, offered, kept)
                if not every_cost.total:
                    read_for, cost = every, every_cost
            if (stop := stop_at_cost(args, cost)) is not None:
                return stop
            metered = MeteredSource(source)
            players = (
                promo_players(settings, args.refresh) if pairs_props(active, offered) else None
            )
            report = promo_report(
                active,
                expired,
                metered,
                now,
                offered,
                rules,
                players,
                read_for=read_for,
                pushes=lazy_pushes(settings, now, pushes),
            )
        if args.same_game is not None:
            text = check_same_game(report, args.same_game, args.price)
        else:
            text = render_promos(replace(report, removed=pruned.removed, spent=metered.spent))
        print(text)
        return 0
    except (PromoFileError, MarketsListError, BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def lazy_pushes(settings: Settings, now: datetime, pushes: PushChances | None) -> LazyPushes:
    """The chance of a push on a whole-number NFL spread or total, read from nflverse only once
    such a line is found. `pushes` takes its place in tests."""
    if pushes is not None:
        return LazyPushes(lambda: pushes)
    return LazyPushes(
        lambda: load_push_chances(
            settings.cache_dir / "nflverse", FileCache(settings.cache_dir), now.date()
        )
    )


def promo_players(settings: Settings, refresh: bool) -> Players | None:
    """Each player's team, for a parlay boost's same-game props. None when Sleeper cannot
    give it, and the report says the props were not paired."""
    with SleeperClient(cache=FileCache(settings.cache_dir), refresh=refresh) as client:
        return players_from(client)


def stop_at_cost(args: argparse.Namespace, cost: ReadCost) -> int | None:
    """The exit status when the promos command stops at what reading the prices would cost,
    having said so: when only the cost was asked for, or it is past the cap. None to read."""
    if args.cost:
        print(render_cost(cost.sport_wide, len(cost.games), cost.one_game))
        return 0
    if cost.one_game > args.max_credits:
        print(render_cost(cost.sport_wide, len(cost.games), cost.one_game))
        print(over_the_cap(cost.one_game, args.max_credits))
        return 1
    return None


def check_promo_arguments(args: argparse.Namespace) -> str | None:
    """Why the promos command's choices do not go together, or None when they do."""
    if args.same_game is not None and (args.promotion is None or args.price is None):
        return "--same-game needs --promotion and --price"
    if args.price is not None and args.same_game is None:
        return "--price goes with --same-game"
    if args.list and args.same_game is not None:
        return "--list reads no prices, so it cannot check one"
    if args.cost and args.same_game is not None:
        return "--cost reads no prices, so it cannot check one"
    if args.list and args.promotion is not None:
        return "--list shows every promotion in the file, so it takes no --promotion"
    return None


def check_same_game(report: PromoReport, number: int, price: float) -> str:
    """What `price` is worth for same-game parlay `number` of the one promotion in the report,
    and the command that logs it."""
    promotion, checked = same_game_price(report, number, price)
    lines = check_lines(checked, promotion, report.generated, report.standing)
    if checked.worth_taking:
        lines += ["", how_to_log(checked.parlay), f"  {log_command(checked, promotion)}"]
    return "\n".join(lines)


def amount(description: str, valid: Callable[[float], bool]) -> Callable[[str], float]:
    """A reader for a number on the command line, which rejects one that is not `valid`."""

    def read(text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            value = math.nan
        if not math.isfinite(value) or not valid(value):
            raise argparse.ArgumentTypeError(f"{text!r} is not {description}")
        return value

    return read


def add_smart_bets_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    smart_bets = commands.add_parser(
        "smart-bets",
        help=f"list the {owner_books('and')} prices that beat the fair price, with stakes",
    )
    smart_bets.add_argument(
        "--bankroll",
        type=amount("an amount above zero", lambda value: value > 0.0),
        metavar="DOLLARS",
        help="the money you have for betting now. With it, stakes are shown in dollars. "
        "Your own money on open bets in the log counts toward the most to stake on their "
        "games, and is not taken off this. With bankroll rules in bankroll.toml the stakes "
        "come from them, and this can only lower the budget",
    )
    smart_bets.add_argument(
        "--max-stake",
        type=amount("an amount above zero", lambda value: value > 0.0),
        metavar="DOLLARS",
        help="the most to stake on one game "
        f"(default: {DEFAULT_MAX_STAKE_SHARE * 100:g}%% of the bankroll, or the maximum "
        "stake of your bankroll rules, which this can only lower)",
    )
    smart_bets.add_argument(
        "--kelly",
        type=amount("a fraction above 0 and at most 1", lambda value: 0.0 < value <= 1.0),
        default=DEFAULT_KELLY_FRACTION,
        metavar="FRACTION",
        help="the fraction of the Kelly amount to stake (default: %(default)s)",
    )
    smart_bets.add_argument(
        "--min-edge",
        type=amount("a percentage of zero or more", lambda value: value >= 0.0),
        default=DEFAULT_MIN_EDGE * 100.0,
        metavar="PERCENT",
        help="the smallest edge to list, as a percentage of the stake (default: %(default)g)",
    )
    smart_bets.add_argument(
        "--sport",
        default=NFL,
        help="the sport to read, by its key at The Odds API (default: %(default)s)",
    )
    smart_bets.add_argument(
        "--markets",
        nargs="*",
        choices=sorted(FEATURED_MARKETS),
        default=sorted(FEATURED_MARKETS),
        metavar="MARKET",
        help="the markets to read for every game at once, each of which costs a credit: "
        "%(choices)s (default: all). Give it with none to read player props alone",
    )
    smart_bets.add_argument(
        "--props",
        nargs="+",
        type=prop_market,
        default=[],
        metavar="MARKET",
        help="player prop markets to read, by The Odds API's keys, such as player_pass_yds "
        "and its alternate lines, player_pass_yds_alternate. Each is read one game at a "
        "time, at a credit for each market in each game",
    )
    smart_bets.add_argument(
        "--games",
        nargs="+",
        default=[],
        metavar="TEAM",
        help="read player props only in the games these teams play, by a part of a "
        'team\'s name, as in "Chiefs" (default: every game that has not kicked off)',
    )
    smart_bets.add_argument(
        "--cost",
        action="store_true",
        help="say what reading the prices would cost and stop. It lists the games, which is "
        "free, and reads no prices",
    )
    smart_bets.add_argument(
        "--max-credits",
        type=whole_number_or_zero,
        default=DEFAULT_MAX_GAME_CREDITS,
        metavar="N",
        help="the most the games read one at a time, for player props, may cost. Past it "
        f"nothing is read (default: {DEFAULT_MAX_GAME_CREDITS})",
    )
    smart_bets.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again, which costs credits, instead of reusing recent ones",
    )


def prop_market(text: str) -> str:
    """A player prop market's key, which is any key but the markets read for every game."""
    name = text.strip()
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a market key: name it as The Odds API spells it, such as "
            "player_pass_yds"
        )
    if name in SPORT_WIDE_MARKETS:
        raise argparse.ArgumentTypeError(
            f"{name!r} is read for every game at once: name it with --markets, not --props"
        )
    return name


def run_smart_bets(
    args: argparse.Namespace,
    settings: Settings,
    odds: OddsSource | None,
    pushes: PushChances | None = None,
) -> int:
    """The smart-bets command. It needs an API key for The Odds API and no Sleeper account.

    `pushes` is for tests. Otherwise the chance of a push is read from nflverse, and only
    when a whole-number spread or total is found.
    """
    now = pennsylvania_now()
    if args.max_stake is not None and args.bankroll is None and not settings.bankroll_file.exists():
        print(
            "error: --max-stake needs --bankroll, which a stake is a share of, or your "
            "bankroll rules in bankroll.toml.",
            file=sys.stderr,
        )
        return 2
    if not args.markets and not args.props:
        print(
            "error: --markets with none named needs --props, or there is nothing to read.",
            file=sys.stderr,
        )
        return 2
    choices = SmartBetChoices(
        args.sport,
        args.markets,
        args.kelly,
        args.min_edge / 100.0,
        props=tuple(args.props),
        teams=tuple(args.games),
    )
    lazy = lazy_pushes(settings, now, pushes)
    # Read before the rules read it again, so a bet said to be in it is always counted there.
    log = bets.logged_bets(settings.bets_file)
    try:
        plan = stake_plan(settings, now, log.bets, args.bankroll, args.max_stake)
        offered = load_pa_markets(settings.markets_file)
        with odds_source(settings, odds, args.refresh) as source:
            if choices.props or args.cost:
                # Listing the games is free, so the cost is known before a credit is spent.
                # Prices kept from the last ten minutes are reused at no cost, so they are
                # left out of the cost and the cap.
                kept = source.kept() if isinstance(source, KeepsPrices) else None
                cost = smart_read_cost(choices, source, now, offered, kept)
                over = cost.one_game > args.max_credits
                if args.cost or over:
                    print(render_smart_cost(cost.sport_wide, len(cost.games), cost.one_game))
                    if args.cost:
                        return 0
                    print(smart_over_the_cap(cost.one_game, args.max_credits))
                    return 1
            metered = MeteredSource(source)
            report = smart_bet_report(
                choices,
                plan,
                metered,
                now,
                offered,
                pushes=lazy,
                in_log=lambda bet: bets.smart_bet_in(log, bet, now),
                log_error=log.error,
            )
            spent = metered.spent if choices.props else None
            missed = bets.history_missed(log, report.bets, now)
            print(render_smart_bets(replace(report, spent=spent, history_error=missed)))
            return 0
    except (MarketsListError, BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def run_check_estimate(
    args: argparse.Namespace, settings: Settings, odds: OddsSource | None
) -> int:
    """The check-estimate command. It needs an API key for The Odds API, and spends credits."""
    now = pennsylvania_now()
    try:
        with odds_source(settings, odds) as source:
            print(estimate_check.run(source, estimate_check.plan_from(args), now))
            return 0
    except OddsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def run_futures(args: argparse.Namespace, settings: Settings, odds: OddsSource | None) -> int:
    """The futures command. It needs an API key; only reading a competition costs credits."""
    now = pennsylvania_now()
    try:
        with odds_source(settings, odds, args.refresh) as source:
            if not isinstance(source, ListsCompetitions):
                print("error: this odds provider does not list its competitions", file=sys.stderr)
                return 1
            print(futures_check.run(source, source, args.competition, now))
            return 0
    except OddsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


@contextmanager
def odds_source(
    settings: Settings, odds: OddsSource | None, refresh: bool = False
) -> Iterator[OddsSource]:
    """The odds provider: the one given, which tests pass in, or The Odds API."""
    if odds is not None:
        yield odds
        return
    with TheOddsApiClient(
        settings.odds_api_key, cache=FileCache(settings.cache_dir), refresh=refresh
    ) as source:
        yield source


def run_check_price(
    args: argparse.Namespace,
    settings: Settings,
    odds: OddsSource | None,
    pushes: PushChances | None = None,
) -> int:
    """The bets check command: what a price typed in is worth. It logs nothing.

    Listing the games is free, so what was typed is checked against them before a credit is
    spent. `pushes` is for tests, as it is for `run_smart_bets`.
    """
    now = pennsylvania_now()
    if args.file is not None:
        # The rules read the log that the settings name, and the stake is to go by this one.
        settings = replace(settings, bets_file=args.file)
    lazy = lazy_pushes(settings, now, pushes)
    # Read before the rules read it again, so a bet said to be in it is always counted there.
    log = bets.logged_bets(settings.bets_file)
    try:
        check_budget(args, settings)
        plan = stake_plan(settings, now, log.bets, args.bankroll, args.max_stake)
        offered = load_pa_markets(settings.markets_file)
        with odds_source(settings, odds, args.refresh) as source:
            typed = typed_bet(
                Typed(
                    args.book,
                    args.market,
                    args.game,
                    args.odds,
                    pick=args.pick,
                    player=args.player,
                    point=args.point,
                    kickoff=args.kickoff,
                    sport=args.sport,
                ),
                CHECK_OPTIONS,
                source.events,
                now,
            )
            kept = source.kept() if isinstance(source, KeepsPrices) else None
            if args.cost:
                print(typed_cost_line(typed_cost(typed, kept)))
                return 0
            metered = MeteredSource(source)
            check = check_typed(
                typed,
                plan,
                metered,
                now,
                offered,
                kept=kept,
                pushes=lazy,
                log=log.bets,
                in_log=lambda bet: bets.smart_bet_in(log, bet, now),
            )
            judged = [] if check.judged.bet is None else [check.judged.bet]
            check = replace(
                check,
                spent=metered.spent,
                log_error=log.error,
                history_error=bets.history_missed(log, judged, now),
            )
            print(render_typed(check, args.file))
            return 0
    except (MarketsListError, BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def check_budget(args: argparse.Namespace, settings: Settings) -> None:
    """Refuse a budget or a maximum stake for a price checked that no stake can be held to."""
    for option, value in (("--bankroll", args.bankroll), ("--max-stake", args.max_stake)):
        if value is not None and not (math.isfinite(value) and value > 0.0):
            raise TypedPriceError(f"{option} is a number of dollars above 0")
    if args.max_stake is not None and args.bankroll is None and not settings.bankroll_file.exists():
        raise TypedPriceError(
            "--max-stake needs --bankroll, which a stake is a share of, or your bankroll rules in "
            "bankroll.toml"
        )


def run_bets(
    args: argparse.Namespace,
    settings: Settings,
    odds: OddsSource | None,
    pushes: PushChances | None = None,
) -> int:
    """The bets commands. They need no Sleeper account, and a key only to read prices."""
    if args.action == "check":
        return run_check_price(args, settings, odds, pushes)
    refresh = getattr(args, "refresh", False)
    if args.action == "close" and args.watch:
        return watch_closes(args, settings, odds)
    warnings: list[str] = []
    try:
        # Flushed, as Python holds stdout back when it is not a terminal: sent with stderr to
        # one pipe or file, as with `2>&1 | tee`, what the command says still comes first.
        print(
            bets.run(
                args,
                settings,
                pennsylvania_now,
                lambda: odds_source(settings, odds, refresh),
                ask=answer,
                warn=warnings.append,
            ),
            flush=True,
        )
    except (bets.BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


# How the end of the input is typed at a terminal: Ctrl+D, which ends no line, or on Windows
# Ctrl+Z then Enter, whose Enter does.
END_TYPED_WITH_ENTER = sys.platform == "win32"

# The most taken in one read of an answer typed at a terminal, which gives a line at most
# this long.
TYPED_MOST = 4096

# What Windows PowerShell puts before what it pipes when its $OutputEncoding is UTF-8 with
# one, as `[Text.Encoding]::UTF8` is: no part of the answer.
BYTE_ORDER_MARK = "\ufeff"


def answer(question: str) -> str | bets.NoAnswer:
    """What is typed in answer to the question, or why there is none. `docker compose exec -T`
    and `ssh` pass on what is typed.

    Ctrl+C answers nothing, so it means no. So does the input's end at a terminal, Ctrl+D or,
    on Windows, Ctrl+Z then Enter, and an answer ended by the input's end rather than Enter,
    wherever it is read: at a terminal, Ctrl+D after it; from a pipe or a file, a last line
    with no line end, which is how `y` then Ctrl+D twice arrives through `exec -T`. So does
    what was read but is not text in the input's encoding, which cannot be yes.

    Elsewhere than a terminal, the input's end with nothing before it cannot be told from no
    input at all: Ctrl+D typed through `exec -T`, or `ssh` without `-t`, arrives just as
    `< /dev/null` or `ssh -n` gives it. That is `NoAnswer.ENDED`. An input that cannot be
    read at all is `NoAnswer.UNREADABLE`: one opened only for writing, as nohup leaves it,
    one closed since the command started, or none, as `<&-` leaves Python. With none, the
    question is not shown, since nothing could answer it. The byte order mark Windows
    PowerShell can put before what it pipes is left out, so `'y' |` is y and `@() |` ends
    the input with nothing before it, as they are without one.

    The answer is read as `read_line` reads it, not with `input()`, which would print the
    question on stderr at a terminal and take an answer ended with Ctrl+D as if its last
    letter were the Enter. The question goes to stdout, as everything after it does, and its
    line is ended before anything else is printed, an error or a warning on stderr included.
    At a terminal, the Enter typed ends it, and on Windows so does the Enter after Ctrl+Z. An
    answer read from a pipe or a file shows nowhere, and Ctrl+C, Ctrl+D and a read that fails
    end no line, so it is ended here.
    """
    if sys.stdin is None:  # Python has no input when the command starts with it closed
        return bets.NoAnswer.UNREADABLE
    print(question, end="", flush=True)
    try:
        line = read_line().removeprefix(BYTE_ORDER_MARK)
    except KeyboardInterrupt, UnicodeDecodeError:  # Ctrl+C, or bytes that are not text
        print(flush=True)
        return ""
    except OSError, ValueError:  # an input that cannot be read, or one closed
        print(flush=True)
        return bets.NoAnswer.UNREADABLE
    terminal = at_terminal()
    entered = line.endswith("\n")
    if not (terminal and (entered or (not line and END_TYPED_WITH_ENTER))):
        print(flush=True)
    if not line:
        return "" if terminal else bets.NoAnswer.ENDED
    if not entered:  # an answer ended by Ctrl+D or the input's end, not by Enter
        return ""
    return line.removesuffix("\n")


def read_line() -> str:
    """A line read from the input, ended with a line end unless the input's end or Ctrl+D
    came first. At a terminal elsewhere than Windows, Ctrl+D after an answer passes on what
    was typed with no line end, where reading a whole line would go on to wait for Enter, so
    the line there is what one read gives. Nothing else reads the input, so Python's own
    buffer of it holds nothing this leaves behind."""
    if sys.platform != "win32" and at_terminal():
        typed = os.read(sys.stdin.fileno(), TYPED_MOST)
        return typed.decode(sys.stdin.encoding, "replace")
    return sys.stdin.readline()


def at_terminal() -> bool:
    """Whether the input is a terminal. One that cannot say, such as one closed, is not."""
    try:
        return sys.stdin is not None and sys.stdin.isatty() and console(sys.stdin)
    except OSError, ValueError:
        return False


if sys.platform == "win32":

    def console(stream: TextIO) -> bool:
        """Whether an input that says it is a terminal is Windows' console. Its null device
        says it is one too, yet `< NUL` gives no answer, as `< /dev/null` does elsewhere. An
        input with no file behind it is taken at its word."""
        try:
            handle = msvcrt.get_osfhandle(stream.fileno())
        except io.UnsupportedOperation:
            return True
        mode = ctypes.c_ulong()
        kernel32 = ctypes.windll.kernel32
        return bool(kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)))

else:

    def console(stream: TextIO) -> bool:
        """Elsewhere than Windows, an input that says it is a terminal is one."""
        return True


def watch_closes(args: argparse.Namespace, settings: Settings, odds: OddsSource | None) -> int:
    """`bets close --watch`: read closing prices near each kickoff until stopped.

    Each read is a fresh one, since a price kept from minutes before is not the close.
    """
    record = Recorder(settings.data_dir, CLOSES, pennsylvania_now)
    try:
        watcher = Watch(
            args.file or settings.bets_file,
            lambda: odds_source(settings, odds, refresh=True),
            lead=timedelta(minutes=args.lead),
            props=args.props,
            clock=pennsylvania_now,
            sleep=pause,
            say=lambda line: print(line, flush=True),
            after=after_look(record, pennsylvania_now),
            record=record,
        )
        watcher.run()
    except BetsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        record.forget()
        print("Stopped watching.", flush=True)
    return 0


def offseason_parts(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    user: User,
    found: Offseason,
) -> Parts | int:
    """What `weekly_parts` gives the values, a trade, the waiver targets or the drafts, while some
    of the leagues count only the seasons to come."""
    leagues = [*found.ahead, *found.kept, *found.over]
    if args.command == "trade" and args.league is None:
        # Unless one is named, a trade is looked for in the leagues with something to count.
        leagues = [*found.ahead, *found.kept]
    chosen = select_leagues(leagues, args.league)
    if found.past is not None and all(league in found.over for league in chosen):
        return say_over(found.past)
    if (reason := one_league_only(args.command, chosen)) is not None:
        print(f"error: {reason}", file=sys.stderr)
        return 2
    parts: list[tuple[Week, list[LeagueLineup]]] = []
    for year, week, over in (
        (found.season + 1, ChosenWeek(found.season + 1, 1, 1, ahead=True), False),
        (found.season, ChosenWeek(found.season, LAST_WEEK, LAST_WEEK), True),
    ):
        part = [league for league in chosen if (league not in found.ahead) is over]
        if not part:
            continue
        data = read_dataset(settings, dataset, year)
        if not over and not has_games(args, data.schedule, week):
            return 1
        context = week_context(args, client, settings, user, data, week, over=over)
        parts.append((context, fetch_lineups(client, user, part)))
    return parts


def show_offseason(args: argparse.Namespace, parts: Parts) -> int:
    """The values or the waiver targets of two parts of leagues between seasons, in one report."""
    context, lineups = parts[0]
    if args.command == "waivers":
        print(waiver_report.render_text(offseason_waivers(parts)))
        return 0
    report = player_values(context, lineups, args.top)
    for others, teams in parts[1:]:
        report = replace(
            report,
            teams=[*report.teams, *player_values(others, teams, args.top).teams],
            # The leagues of the season that is over count from that season's own statistics.
            season_notes=[
                f"For the {report.season} leagues: {note}" for note in report.season_notes
            ],
        )
    print(render_values(report))
    return 0


def show_draft(
    args: argparse.Namespace, client: SleeperClient, parts: Parts, read: Callable[[], Parts | int]
) -> int:
    """`draft`: each league's drafts that are not over, and with `--watch` each again as picks are
    made and the values of players listed change, until every draft is over or the watch is stopped.
    `read` reads the leagues from the start, as `parts` were, for a watch to work the values out
    again."""
    report = draft_reports(parts, args.top)
    print(render_draft(report), flush=True)
    if not args.watch:
        return 0
    if not report.following:
        print(NOTHING_TO_FOLLOW, flush=True)
        return 0
    print(
        f"Reading each draft again every {WATCH_SECONDS:.0f} seconds. Press Ctrl+C to stop.",
        flush=True,
    )
    try:
        return watch_drafts(client, parts, report, read)
    except KeyboardInterrupt:
        print("Stopped following the drafts.", flush=True)
        return 0


def watch_drafts(
    client: SleeperClient, parts: Parts, report: DraftReport, read: Callable[[], Parts | int]
) -> int:
    """Read the drafts of a report again at each look, and show those that changed, until none is
    left to follow. `parts` are what the report was made from."""
    first = valued = report
    worked_out = pennsylvania_now()
    due = values_due(report, worked_out)
    # Whether the last try to work the values out again failed, and why until it has been said.
    failing, unsaid = False, ""
    while report.following:
        pause(WATCH_SECONDS)
        if pennsylvania_now() >= due:
            client.drop_old_players()
            try:
                found = read()
                if isinstance(found, int):
                    return found
                parts = same_projections(found, parts)
                valued = values_again(parts, valued)
                if failing and not unsaid:
                    print("The values are up to date again.", flush=True)
                failing, unsaid = False, ""
                worked_out = pennsylvania_now()
                due = values_due(valued, worked_out)
            except (SleeperError, NflverseError) as error:
                if not failing:
                    unsaid = (
                        f"{unread(error)}, so the values are still those from "
                        f"{worked_out:%Y-%m-%d %H:%M %Z}. Trying again every "
                        f"{VALUES_RETRY // timedelta(minutes=1)} minutes."
                    )
                failing = True
                due = pennsylvania_now() + VALUES_RETRY
        # The picks need less of Sleeper than the values do, and are shown without them.
        try:
            again = read_again(client, valued)
        except SleeperError as error:
            print(f"{unread(error)}. Trying again.", flush=True)
            continue
        if unsaid:
            print(unsaid, flush=True)
            unsaid = ""
        changed = changed_leagues(report, again)
        if changed:
            print(f"\n{render_boards(changed, again.players)}", flush=True)
        report = valued = again
    # A draft is left behind, and not over, once its league has nothing left to value.
    left = any(
        was.boards and not league.boards
        for was, league in zip(first.leagues, report.leagues, strict=True)
    )
    print(NOTHING_TO_FOLLOW if left else ALL_OVER, flush=True)
    return 0


def unread(error: SleeperError | NflverseError) -> str:
    source = "Sleeper" if isinstance(error, SleeperError) else "nflverse"
    return f"{source} could not be read just now ({error})"


def offseason_waivers(parts: Parts) -> WaiverReport:
    """The waiver targets of the leagues of each part between seasons, in one report: those of
    the next season's first, then those of the season that is over."""
    context, lineups = parts[0]
    report = waiver_targets(context, lineups, COMMANDS)
    for others, teams in parts[1:]:
        every = [*report.teams, *waiver_targets(others, teams, COMMANDS).teams]
        report = replace(
            report,
            teams=every,
            notes=waiver_notes(context, every, COMMANDS),
            # The leagues of the season that is over count from that season's own statistics.
            season_notes=[
                f"For the {report.season} leagues: {note}" for note in report.season_notes
            ],
        )
    return report


def main(  # noqa: PLR0913 - every argument after `argv` is a stand-in for tests
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    client: SleeperClient | None = None,
    dataset: Dataset | None = None,
    odds: OddsSource | None = None,
    pushes: PushChances | None = None,
) -> int:
    """Run the command line. `settings`, `client`, `dataset`, `odds` and `pushes` are for
    tests."""
    args = build_parser().parse_args(argv)
    settings = settings or load_settings()
    try:
        source_factory(settings.projection_source)
    except UnknownSourceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    # The commands that need neither Sleeper nor the odds.
    alone = {
        "serve": run_serve,
        "password": run_password,
        "push-key": run_push_key,
        "age-curves": run_age_curves,
        "backup": run_backup,
    }
    if args.command in alone:
        return alone[args.command](args, settings)
    if args.command == "refresh":
        # Sleeper's player list, which needs no account.
        return run_refresh(
            args,
            settings,
            client=client,
            clock=pennsylvania_now,
            sleep=pause,
        )
    betting: dict[str, Callable[[argparse.Namespace, Settings, OddsSource | None], int]] = {
        "promos": lambda args, settings, odds: run_promos(args, settings, odds, pushes),
        "smart-bets": lambda args, settings, odds: run_smart_bets(args, settings, odds, pushes),
        "bets": lambda args, settings, odds: run_bets(args, settings, odds, pushes),
        "check-estimate": run_check_estimate,
        "futures": run_futures,
    }
    if args.command in betting:
        return betting[args.command](args, settings, odds)
    return run_leagues(args, settings, client, dataset)


def run_leagues(
    args: argparse.Namespace,
    settings: Settings,
    client: SleeperClient | None,
    dataset: Dataset | None,
) -> int:
    """The commands that read Sleeper. `client` and `dataset` are for tests."""
    watches = {"alerts": watch_alerts, "digest": watch_digest}
    if args.command in watches and args.watch:
        # Each check opens a client of its own, which reads Sleeper afresh.
        return watches[args.command](
            args,
            settings,
            client=client,
            dataset=dataset,
            clock=pennsylvania_now,
            sleep=pause,
        )
    owns_client = client is None
    if client is None:
        # The backtest command has no --refresh: it reads a league's rules at most.
        refresh = getattr(args, "refresh", False)
        client = SleeperClient(cache=FileCache(settings.cache_dir), refresh=refresh)
    try:
        if args.command == "backtest":
            return run_backtest(args, client, settings, dataset, pennsylvania_now())
        return run(args, client, settings, dataset)
    except (SleeperError, NflverseError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        if owns_client:
            client.close()
