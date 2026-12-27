"""The reviews of the draft, the trades and the waiver moves, laid out for a page.

`sportstools review draft`, `review trades` and `review waivers` print each league's
drafts, trades or moves as indented text with tables in it. A page shows the same words
in parts: a section for each draft, trade or move, with its sentences, its tables and what
else it brought. A league with a waiver budget has a section before its moves for what every
claim in it went for. The web app and the HTML report both show this layout, and its words
are the report modules' own.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.review import claim_report, draft_report, trade_report, waiver_report
from sportstools.review.claims import summarize_claims
from sportstools.review.draft_review import DraftReview, DraftsReview, TeamDrafts
from sportstools.review.report import graded_line
from sportstools.review.trade_review import TeamTrades, TradesReview
from sportstools.review.trades import Moved
from sportstools.review.waiver_review import TeamWaivers, WaiversReview
from sportstools.review.waivers import Move
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.waivers.report import KEEPER_TYPES


@dataclass(frozen=True)
class Table:
    # What the table holds, when a section has more than one: "You got", "You gave up".
    title: str | None
    header: list[str]
    rows: list[list[str]]
    # What a mark in the table means, when a row has one.
    note: str | None = None


@dataclass(frozen=True)
class Section:
    """One draft, trade or waiver move, or what a league's waiver claims went for."""

    heading: str
    # What it came to, in sentences, before its tables.
    lines: list[str]
    tables: list[Table]
    # What else it brought, after its tables.
    after: list[str]


@dataclass(frozen=True)
class TeamLayout:
    """One league's draft, trades or moves."""

    entry: LeagueLineup
    # Why there is nothing to review in this league. None when there is a review.
    skipped: str | None
    # The league's trades or moves in a few sentences. Each draft has its own, so a league's
    # drafts have only the line on its last week, when the review grades later weeks.
    summary: list[str]
    sections: list[Section]
    # That a keeper or dynasty league's players can be worth more than this season.
    closing: list[str]


@dataclass(frozen=True)
class Layout:
    """A season's draft, trades or moves in every league."""

    title: str
    # The weeks they are graded on.
    graded: str
    teams: list[TeamLayout]
    notes: list[str]


def notes(kind: Sequence[str]) -> list[str]:
    """A review's notes, with where its statistics come from."""
    return [*kind, ATTRIBUTION]


def _skipped(entry: LeagueLineup, why: str | None) -> TeamLayout:
    return TeamLayout(entry, why or "", [], [], [])


def _closing(note: str, entry: LeagueLineup) -> list[str]:
    return [note] if entry.league.settings.type in KEEPER_TYPES else []


def _draft_section(review: DraftReview) -> Section:
    heading, *lines = draft_report.summary_lines(review)
    header = list(draft_report.PICK_COLUMNS)
    tables = []
    if review.picks:
        rows = [list(draft_report.pick_cells(pick, mark_trades=True)) for pick in review.picks]
        tables.append(Table(None, header, rows, draft_report.traded_for_note(review)))
    if review.traded_away:
        rows = [list(draft_report.pick_cells(pick)) for pick in review.traded_away]
        tables.append(Table(draft_report.TRADED_AWAY_TITLE, header, rows))
    after = []
    today = [list(cells) for cells in draft_report.today_rows(review)]
    if today and review.worths is not None:
        columns = list(draft_report.TODAY_COLUMNS)
        note = draft_report.traded_for_note(review)
        tables.append(Table(draft_report.TODAY_TITLE, columns, today, note))
        after.append(draft_report.today_basis(review.worths))
    return Section(heading, lines, tables, after)


def _draft_team(team: TeamDrafts) -> TeamLayout:
    if team.skipped is not None:
        return _skipped(team.entry, team.skipped)
    sections = [_draft_section(review) for review in team.drafts]
    closing = [note for note in (team.no_today, draft_report.keeper_note(team)) if note]
    return TeamLayout(team.entry, None, draft_report.team_lines(team), sections, closing)


def draft_layout(report: DraftsReview) -> Layout:
    """The picks made in a season's drafts, as `review draft` prints them."""
    teams = [_draft_team(team) for team in report.teams]
    return Layout(
        draft_report.title(report),
        graded_line(report.weeks, report.gaps),
        teams,
        notes(draft_report.NOTES),
    )


def _trade_team(team: TeamTrades) -> TeamLayout:
    roster, summary, today = team.roster, team.summary, team.today
    if team.skipped is not None or summary is None or roster is None:
        return _skipped(team.entry, team.skipped)
    header = list(trade_report.columns(today))

    def side(words: str, players: Sequence[Moved]) -> Table:
        rows = [list(trade_report.player_cells(player, today)) for player in players]
        return Table(words, header, rows)

    sections = [
        Section(
            trade_report.heading(trade, roster, team.names),
            trade_report.result_lines(trade, roster, team.names, today),
            [side(words, players) for words, players in trade_report.sides(trade, roster)],
            trade_report.extra_lines(trade, roster, team.names, today),
        )
        for trade in team.trades
    ]
    closing = [note for note in (team.no_today, trade_report.keeper_note(team)) if note]
    return TeamLayout(
        team.entry,
        None,
        trade_report.team_lines(
            summary, team.out_after, team.trades, roster, today, last_week=team.last_week
        ),
        sections,
        closing,
    )


def trades_layout(report: TradesReview) -> Layout:
    """A season's trades, as `review trades` prints them."""
    teams = [_trade_team(team) for team in report.teams]
    return Layout(
        trade_report.title(report),
        graded_line(report.weeks, report.gaps),
        teams,
        notes(trade_report.NOTES),
    )


def _move_section(move: Move, roster: int, team: TeamWaivers) -> Section:
    heading = waiver_report.heading(move, roster, team.names)
    if move.failed:
        return Section(heading, waiver_report.failed_lines(move), [], [])
    tables = []
    if move.adds:
        rows = [list(waiver_report.pickup_cells(pickup)) for pickup in move.adds]
        tables.append(Table(None, list(waiver_report.PICKUP_COLUMNS), rows))
    dropped = waiver_report.drops_line(move)
    lines = waiver_report.next_bid_lines(move, roster, team.names)
    return Section(heading, lines, tables, [dropped] if dropped else [])


def _claims_sections(team: TeamWaivers, roster: int) -> list[Section]:
    """What every claim in the league went for: one section, or none without a claim."""
    summary = summarize_claims(team.claims, roster)
    if summary is None:
        return []
    rows = [list(cells) for cells in claim_report.rows(team.claims, roster, team.names)]
    table = Table(None, list(claim_report.CLAIM_COLUMNS), rows)
    rest = claim_report.rest_line(team.claims)
    lines = claim_report.summary_lines(summary)
    return [Section(claim_report.TITLE, lines, [table], [rest] if rest else [])]


def _waiver_team(team: TeamWaivers) -> TeamLayout:
    roster, summary = team.roster, team.summary
    if team.skipped is not None or summary is None or roster is None:
        return _skipped(team.entry, team.skipped)
    return TeamLayout(
        team.entry,
        None,
        waiver_report.team_lines(summary, team.out_after, team.last_week, team.season_over),
        [
            *_claims_sections(team, roster),
            *(_move_section(move, roster, team) for move in team.moves),
        ],
        _closing(waiver_report.KEEPER_NOTE, team.entry),
    )


def waivers_layout(report: WaiversReview) -> Layout:
    """A season's waiver claims and free-agent moves, as `review waivers` prints them."""
    teams = [_waiver_team(team) for team in report.teams]
    return Layout(
        waiver_report.title(report),
        graded_line(report.weeks, report.gaps),
        teams,
        notes(waiver_report.NOTES),
    )
