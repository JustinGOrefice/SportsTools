"""The review of the owner's trades, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository. The figures are results, so they keep two decimal places,
as the other reviews do.
"""

from collections.abc import Mapping, Sequence

from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.review.report import amount, counted, ended_line, graded_line, joined
from sportstools.review.today import Today
from sportstools.review.trade_review import TeamTrades, TradesReview
from sportstools.review.trades import (
    Moved,
    Released,
    Trade,
    TradesSummary,
    ledger,
    side_worth,
    summarize_worth,
)
from sportstools.sleeper.models import BudgetMove, TradedPick
from sportstools.values.picks import PickValue
from sportstools.waivers.report import KEEPER_TYPES, unread_line, weeks_label

NOTES = (
    "In the lineup means a player's points in the lineup of the team that got him, in the "
    "weeks after the trade, as Sleeper recorded them. Points on the bench, or after he was "
    "traded on or dropped, gave that team nothing.",
    "Since the trade means what a player scored in the weeks after it wherever he played, "
    "worked out from nflverse's statistics under the league's own rules. It is hindsight: "
    "what a team would have had if he had stayed. Players released to make room count "
    "among what a team gave up there.",
    "A week counts when its first game kicked off after the trade went through. A week of "
    "the playoffs without a game, and the weeks after a team was eliminated, count for "
    "nobody. Once your team is out of the league, nothing later counts on any measure.",
    "Both measures are results. An injury after a trade counts as much as a bad choice "
    "does. The tool gave no advice on the trade, so it has nothing of its own to compare.",
    "A pick of this season's draft is followed to the player taken with it. Any other pick "
    "has yet to bring any points, so it counts on neither measure; where the worth today is "
    "shown, a pick still to be used counts there at its value as a rookie pick.",
    "A team defence counts its team's games, and a defender his own, those in which he did "
    "nothing that scores included.",
    "Weeks started counts the weeks he was in the lineup out of the weeks he was on the "
    "active roster, as Sleeper lists it for each week. That list leaves out the reserve and "
    "taxi lists, so a week a player spent on IR counts as a week he was not on the roster.",
    "Sleeper's transactions are read week by week, from week 1 to the last finished week.",
)

KEEPER_NOTE = (
    "This is a keeper or dynasty league. A player there can be worth more than this "
    "season, which is all that is counted here."
)

LATER_KEEPER_NOTE = (
    "This is a dynasty league. The points count this season only; the worth today counts the "
    "seasons after it too, and the picks still to be used."
)

PLAYER_WIDTH = 34

# The columns of a table of the players in a trade.
PLAYER_COLUMNS = ("Player", "In the lineup", "Weeks started", "Since the trade")

# The column the table has besides them where the league has a worth today.
TODAY_COLUMN = "Worth today"

NOT_VALUED = "no value today"

# Each side of a trade, as the table heads its players.
GOT = "You got"
GAVE = "You gave up"


def _header(*, today: bool = False) -> str:
    player, started, weeks, since = PLAYER_COLUMNS
    line = f"      {player:<{PLAYER_WIDTH}}{started:>15}{weeks:>15}{since:>17}"
    return f"{line}{TODAY_COLUMN:>16}" if today else line


HEADER = _header()
TODAY_HEADER = _header(today=True)


def columns(today: Today | None) -> tuple[str, ...]:
    """The columns of a table of the players in a trade, with the worth today where there
    is one."""
    return (*PLAYER_COLUMNS, TODAY_COLUMN) if today is not None else PLAYER_COLUMNS


def title(report: TradesReview) -> str:
    return f"Review of your teams' trades in {report.season}"


def describe(player: Moved | Released) -> str:
    return f"{player.name} ({player.position})" if player.position else player.name


def possessive(name: str) -> str:
    return "your" if name == "your team" else f"{name}'s"


def team(names: Mapping[int, str], roster: int) -> str:
    return names.get(roster, f"team {roster}")


def describe_pick(pick: TradedPick, names: Mapping[int, str]) -> str:
    """A pick by its season, round and the team whose place in the round it is."""
    return f"{possessive(team(names, pick.roster_id))} {pick.season} round {pick.round} pick"


# A row's cells, in the order of `columns`.
PlayerCells = tuple[str, ...]


def worth_cell(player: Moved | Released, today: Today) -> str:
    worth = today.worth(player.player_id)
    return NOT_VALUED if worth is None else f"{worth.total:.2f}"


def player_cells(player: Moved, today: Today | None = None) -> PlayerCells:
    """A player in a trade as the cells of a row, in the order of `columns`."""
    since = "" if player.since is None else f"{player.since.points:.2f}"
    started = f"{player.weeks_started} of {player.weeks_rostered}"
    cells = (describe(player), f"{player.started:.2f}", started, since)
    return cells if today is None else (*cells, worth_cell(player, today))


def player_row(player: Moved, today: Today | None = None) -> str:
    label, points, started, since, *worth = player_cells(player, today)
    line = f"      {label:<{PLAYER_WIDTH}}{points:>15}{started:>15}{since:>17}"
    return f"{line}{worth[0]:>16}" if worth else line


def heading(trade: Trade, roster: int, names: Mapping[int, str]) -> str:
    partners = joined([team(names, other) for other in trade.partners(roster)])
    when = f"Week {trade.week} trade" if trade.week is not None else "Trade"
    if trade.weeks:
        return f"{when} with {partners}, graded on {weeks_label(trade.weeks)}."
    return f"{when} with {partners}. {nothing_to_grade(trade.out_after)}"


def nothing_to_grade(out_after: int | None, them: str = "it", since: str = "since") -> str:
    """Why a trade or a move, or all of a team's, has no week to be graded on."""
    if out_after is not None:
        return (
            f"Your team was out of the league after week {out_after}, so there is nothing to "
            f"grade {them} on."
        )
    return f"No week has finished {since}, so there is nothing to grade."


def out_line(out_after: int | None) -> str | None:
    """That the league put the team out, and from when nothing is graded."""
    if out_after is None:
        return None
    return (
        f"Sleeper shows your team without players from week {out_after + 1} on, so nothing "
        f"after week {out_after} is graded."
    )


def result_line(trade: Trade, roster: int, names: Mapping[int, str]) -> str:
    """What each side got in its lineup, and who came out ahead by it."""
    side = ledger(trade, roster)
    margin = side.margin
    if margin == 0:
        verdict = "level"
    else:
        verdict = f"{margin:+,.2f} {'to you' if margin > 0 else 'against you'}"
    got = f"You got {amount(side.got_started)} points in your lineup from it"
    receivers = sorted({player.receiver for player in trade.gave(roster)})
    if not receivers:
        return f"{got}, and gave up no player: {verdict}."
    them = team(names, receivers[0]) if len(receivers) == 1 else "the teams that got your players"
    return (
        f"{got}, and {them} got {amount(side.gave_started)} in theirs from the players you "
        f"gave up: {verdict}."
    )


def since_line(trade: Trade, roster: int) -> str | None:
    """What the players on each side scored wherever they played."""
    side = ledger(trade, roster)
    players: list[Moved | Released] = [
        *trade.got(roster),
        *trade.gave(roster),
        *trade.let_go(roster),
    ]
    if all(player.since is None for player in players):
        return None
    released = " or released" if trade.let_go(roster) else ""
    return (
        f"Since the trade, wherever they played, the players you got scored "
        f"{amount(side.got_since)} and the ones you gave up{released} {amount(side.gave_since)}."
    )


def _valued(pick: TradedPick, value: PickValue | None, names: Mapping[int, str]) -> str:
    """A pick with its value today: the average over the places it may have, and the least and
    the most it can be by where it falls."""
    described = describe_pick(pick, names)
    if value is None:
        return f"{described} ({NOT_VALUED})"
    if value.lowest == value.highest:
        return f"{described}, worth {amount(value.later)} today"
    return (
        f"{described}, worth {amount(value.later)} today "
        f"({amount(value.lowest)} to {amount(value.highest)} by where it falls in the round)"
    )


def pick_lines(
    picks: Sequence[TradedPick],
    roster: int,
    names: Mapping[int, str],
    today: Today | None = None,
) -> list[str]:
    """The picks that changed hands and are not followed to a player, with their value today
    where the league has a worth today."""
    lines = []
    for words, held in (
        ("got", [pick for pick in picks if pick.owner_id == roster]),
        ("gave up", [pick for pick in picks if pick.previous_owner_id == roster]),
    ):
        if not held:
            continue
        if today is None:
            listed = joined([describe_pick(pick, names) for pick in held])
            lines.append(f"You also {words} {listed}, not valued here.")
        else:
            listed = joined([_valued(pick, today.pick(pick), names) for pick in held])
            lines.append(f"You also {words} {listed}.")
    return lines


def _verdict(margin: float) -> str:
    if margin == 0:
        return "level"
    return f"{margin:+,.2f} {'to you' if margin > 0 else 'against you'}"


def worth_line(trade: Trade, roster: int, today: Today) -> str:
    """What each side of a trade is worth today."""
    side = side_worth(trade, roster, today)
    verdict = _verdict(side.margin)
    released = " or released" if trade.let_go(roster) else ""
    line = (
        f"Worth today, what you got comes to {amount(side.got_total)} and what you gave up"
        f"{released} comes to {amount(side.gave_total)}: {verdict}."
    )
    if side.unvalued == 1:
        line += " One player or pick in it has no value today."
    elif side.unvalued:
        line += f" {side.unvalued} players or picks in it have no value today."
    return line


def budget_lines(moves: Sequence[BudgetMove], roster: int, names: Mapping[int, str]) -> list[str]:
    lines = []
    for move in moves:
        budget = f"${move.amount} of waiver budget"
        if move.receiver == roster:
            lines.append(f"You got {budget} from {team(names, move.sender)}.")
        elif move.sender == roster:
            lines.append(f"You sent {budget} to {team(names, move.receiver)}.")
    return lines


def drafted_line(trade: Trade, roster: int, names: Mapping[int, str]) -> str | None:
    """Which players came in the trade as picks of this season's draft."""
    taken = [
        (player.name, describe_pick(player.pick, names))
        for player in (*trade.got(roster), *trade.gave(roster))
        if player.pick is not None
    ]
    if not taken:
        return None
    (name, pick), *rest = taken
    first = f"{name} was taken with {pick}"
    if not rest:
        return f"{first}."
    return f"{first}, and {joined([f'{other} with {its}' for other, its in rest])}."


def released_line(released: Sequence[Released]) -> str | None:
    if not released:
        return None
    described = []
    for player in released:
        since = "" if player.since is None else f", who scored {amount(player.since.points)} since"
        described.append(f"{describe(player)}{since}")
    return f"To make room you released {joined(described)}."


def result_lines(
    trade: Trade, roster: int, names: Mapping[int, str], today: Today | None = None
) -> list[str]:
    """What each side of a trade got, once a week has finished since it, and what each is
    worth today where the league has a worth today."""
    sentences = []
    if trade.weeks:
        sentences += [result_line(trade, roster, names), since_line(trade, roster)]
    if today is not None:
        sentences.append(worth_line(trade, roster, today))
    return [line for line in sentences if line]


def sides(trade: Trade, roster: int) -> list[tuple[str, Sequence[Moved]]]:
    """The players each side got, under the words the table heads them with."""
    return [
        (words, players)
        for words, players in ((GOT, trade.got(roster)), (GAVE, trade.gave(roster)))
        if players
    ]


def extra_lines(
    trade: Trade, roster: int, names: Mapping[int, str], today: Today | None = None
) -> list[str]:
    """What else a trade brought: the picks behind its players, releases, picks and budget."""
    extras = [
        drafted_line(trade, roster, names),
        released_line(trade.let_go(roster)),
        *pick_lines(trade.picks, roster, names, today),
        *budget_lines(trade.budget, roster, names),
    ]
    return [line for line in extras if line]


def trade_lines(
    trade: Trade, roster: int, names: Mapping[int, str], today: Today | None = None
) -> list[str]:
    lines = [f"  {heading(trade, roster, names)}"]
    lines += [f"    {line}" for line in result_lines(trade, roster, names, today)]
    both = sides(trade, roster)
    if both:
        lines.append(HEADER if today is None else TODAY_HEADER)
        for words, players in both:
            lines.append(f"    {words}")
            lines += [player_row(player, today) for player in players]
    lines += [f"    {line}" for line in extra_lines(trade, roster, names, today)]
    return lines


def summary_line(summary: TradesSummary, out_after: int | None = None) -> str:
    """A league's trades in a sentence or two."""
    made = f"Your team made {counted(summary.trades, 'trade')}."
    if not summary.graded:
        return f"{made} {nothing_to_grade(out_after, 'them')}"
    if summary.graded < summary.trades:
        verb = "has" if summary.graded == 1 else "have"
        made += f" {summary.graded} of them {verb} a finished week since."
    margin = summary.margin
    total = (
        f"The players you got scored {amount(summary.got_started)} points in your lineup, and "
        f"the players you gave up {amount(summary.gave_started)} in the lineups of the teams "
        f"that got them"
    )
    if margin == 0:
        total += ", which is level."
    else:
        total += f": {margin:+,.2f} {'to you' if margin > 0 else 'against you'}."
    if summary.graded == 1:
        return f"{made} {total}"
    parts = [
        f"{word} in {number}"
        for word, number in (
            ("ahead", summary.ahead),
            ("behind", summary.behind),
            ("level", summary.level),
        )
        if number
    ]
    record = f"By that measure you came out {joined(parts)}."
    return f"{made} {total} {record}"


def today_summary_line(trades: Sequence[Trade], roster: int, today: Today) -> str | None:
    """A league's trades added up by what each side is worth today."""
    found = summarize_worth(trades, roster, today)
    if found is None:
        return None
    verdict = _verdict(found.margin)
    line = (
        f"Worth today, what your trades got you comes to {amount(found.got)} and what they gave "
        f"up comes to {amount(found.gave)}: {verdict}."
    )
    if len(trades) == 1:
        return line
    parts = [
        f"{word} in {number}"
        for word, number in (
            ("ahead", found.ahead),
            ("behind", found.behind),
            ("level", found.level),
        )
        if number
    ]
    return f"{line} By that measure you came out {joined(parts)}."


def today_basis(today: Today) -> str:
    """How the worth today is measured, in a sentence or two, then that the later weeks count in
    full where the chances they would count at are not known."""
    if today.ended:
        covers = "in the seasons after this one"
    elif today.counts_later:
        covers = "for the rest of this season and the seasons after it"
    else:
        covers = "for the rest of this season"
    line = (
        f"Worth today is a player's value over a replacement player {covers}, by the tool's values."
    )
    if today.counts_later:
        line += (
            " A pick still to be used is worth its value as a rookie pick: until its place is "
            "known, the average over where it may fall, by the standings for the next draft and "
            "over the whole round for later ones."
        )
    unread = unread_line(today.unread_week)
    return line if unread is None else f"{line} {unread}"


def team_lines(  # noqa: PLR0913 - all but the summary are optional
    summary: TradesSummary,
    out_after: int | None,
    trades: Sequence[Trade] = (),
    roster: int | None = None,
    today: Today | None = None,
    *,
    last_week: int | None = None,
) -> list[str]:
    """A league's trades in a sentence or two, and from when nothing is graded, with what
    they are worth today where the league has a worth today. `last_week` is the league's
    last week, when the review grades later weeks in another league."""
    out = out_line(out_after)
    ended = ended_line(last_week)
    lines = [summary_line(summary, out_after), *(line for line in (out, ended) if line)]
    if today is not None and roster is not None:
        worth = today_summary_line(trades, roster, today)
        lines += [line for line in (worth, today_basis(today), *today.missing) if line]
    return lines


def keeper_note(team: TeamTrades) -> str | None:
    """That a keeper or dynasty league's players can be worth more than this season, and
    whether the worth today counts that. None in any other league."""
    if team.entry.league.settings.type not in KEEPER_TYPES:
        return None
    if team.today is not None and team.today.counts_later:
        return LATER_KEEPER_NOTE
    return KEEPER_NOTE


def _text_team(trades: TeamTrades) -> str:
    entry = trades.entry
    name = f": {entry.lineup.team_name}" if entry.lineup else ""
    lines = [f"{entry.league.name} ({entry.league.season}){name}"]
    if trades.skipped is not None or trades.summary is None or trades.roster is None:
        return "\n".join([*lines, f"  {trades.skipped or ''}"])
    summary = team_lines(
        trades.summary,
        trades.out_after,
        trades.trades,
        trades.roster,
        trades.today,
        last_week=trades.last_week,
    )
    lines += [f"  {line}" for line in summary]
    for trade in trades.trades:
        lines += ["", *trade_lines(trade, trades.roster, trades.names, trades.today)]
    closing = [note for note in (trades.no_today, keeper_note(trades)) if note]
    lines += [line for note in closing for line in ("", f"  {note}")]
    return "\n".join(lines)


def render_text(report: TradesReview) -> str:
    """The review for the terminal."""
    header = f"{title(report)}\n{graded_line(report.weeks, report.gaps)}"
    sections = [_text_team(team) for team in report.teams]
    notes = "\n".join((*NOTES, ATTRIBUTION))
    return "\n\n".join([header, *sections, notes])
