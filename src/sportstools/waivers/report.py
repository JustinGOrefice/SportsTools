"""The waiver targets for a week, as text for the terminal and as a section of the HTML page.

Like the start/sit report, everything shown comes from the owner's leagues, so the output is
real league data and belongs outside the repository.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from html import escape

from sportstools.lineup.guillotine import BEST_BALL_LATER
from sportstools.lineup.playoffs import Out
from sportstools.lineup.playoffs_report import chance_text
from sportstools.lineup.playoffs_report import weeks_label as named_weeks
from sportstools.lineup.report import (
    describe,
    html_card,
    html_figures,
    html_player,
    html_prose,
    html_tag,
    percent,
    team_title,
)
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.base import ProjectionSource
from sportstools.projections.model import UsageModel
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup, LineupPlayer
from sportstools.sleeper.models import League
from sportstools.waivers.targets import (
    MARGIN_BASIS,
    STASH_MARGIN,
    TRENDING_HOURS,
    PastClaims,
    Target,
    WaiverAdvice,
    Watched,
)

# Sleeper's league types whose rosters carry over to the next season.
KEEPER_TYPES = frozenset({1, 2})

NO_MOVE = "No move this week: nobody available clearly beats your bench."

# The same after the line on a roster that locks. No move uses a reserve spot once it is locked,
# so somebody may beat the bench who would only need one.
NO_MOVE_LOCKED = (
    "No move this week: with your roster as it is, nobody available clearly beats your bench."
)

# The same between seasons in a dynasty league, after the line that says which seasons count.
NO_STASH = (
    f"No move: nobody available is worth at least {STASH_MARGIN:.0f} points more in those "
    "seasons than the player you would drop."
)
# The same where somebody is, but only more than players whose games this week have started.
NO_DROP = (
    "No move for now: each player of yours you would drop for somebody worth at least "
    f"{STASH_MARGIN:.0f} points more in those seasons has started his game this week, so he is "
    "not the drop."
)

KEEPER_NOTE = (
    "This is a keeper or dynasty league. The values only cover these weeks, so a drop can "
    "cost more than it shows."
)

# Shown in a league whose moves count the seasons after this one, with the cap on the
# seasons counted where one is set.
DYNASTY_NOTE = (
    "This is a dynasty league, so each move also counts what the players are worth after "
    "this season, from `sportstools values`: the target's later value less the drop's. The "
    "drop is the player who costs least this season and after it together, and the targets "
    "are ranked by both. A player who does not clearly add points this season is suggested "
    f"as a stash only when the move adds at least {STASH_MARGIN:.0f} points this season and "
    f"after it together, {MARGIN_BASIS}."
)

# How a move that counts only the seasons to come is judged.
_LATER_ONLY = (
    "so each move counts what the players are worth in the seasons to come, from `sportstools "
    "values`: the target's later value less the drop's. The drop is the player worth least then, "
    f"and a move is listed only when it adds at least {STASH_MARGIN:.0f} points, {MARGIN_BASIS}. "
    "A player with no later value is never the drop"
)
# The note between seasons, and for a team with no week left that counts while the season goes
# on.
STASHES_NOTE = f"This is a dynasty league between seasons, {_LATER_ONLY}."
OUT_STASHES_NOTE = (
    f"This is a dynasty league, {_LATER_ONLY}, nor is one whose game this week has started."
)

# Why a stash has no bid then, in a league with a waiver budget.
_NO_BID = "No bid is suggested, because a bid goes by the points a move adds in a season's weeks,"
NO_BID = f"{_NO_BID} and none is counted between seasons."
OUT_NO_BID = f"{_NO_BID} and no week left of this season counts for your team."


def no_moves(out: Out) -> str:
    """Why a team with no week left that counts gets no move, outside a dynasty league."""
    return (
        f"Your team {out}, so what a move adds this season is not counted, and none is suggested."
    )


def later_only(out: Out, counted: str) -> str:
    """Why the moves of a dynasty team with no week left that counts are stashes alone, for the
    seasons `counted`, as "the seasons from 2027 on"."""
    return f"Your team {out}, so a move counts only {counted}."


def no_game_in(idle: Sequence[int]) -> str:
    """The weeks left in which a team has no game in its league's playoffs, as a report says it
    after "Your team has"."""
    return f"no game in {named_weeks(idle)} of the league's playoffs"


def idle_line(idle: Sequence[int]) -> str | None:
    """That the weeks left in which a team has no game in its league's playoffs, such as one of
    its bye, are not counted. None where there is none."""
    if not idle:
        return None
    return f"Your team has {no_game_in(idle)}, so a move's points then are not counted."


def closed(over: str, following: int, *, championship: bool = True) -> str:
    """Why a league suggests no move once its championship is over, after `over`, the line
    that says it is: Sleeper's help pages say that a move made then does not carry over. A
    league without playoffs (`championship` False) has no championship, so its season's end
    is named in its place."""
    end = "the championship" if championship else "the end of its season"
    return (
        f"{over} No move is suggested: Sleeper does not carry a move made between {end} and "
        f"the league's renewal into its {following} season. Moves open again in the "
        f"{following} league."
    )


def after_draft(season: str) -> str:
    """Why a league renewed for `season`, such as a dynasty or keeper league, suggests no move
    before its draft is over: one under way, or one with a date in a league whose settings are
    those of the leagues seen to take no add before it."""
    return (
        f"No move is suggested yet: adds open after the league's {season} draft, which is not over."
    )


def may_wait(season: str) -> str:
    """Why the moves of a league renewed for `season`, such as a dynasty or keeper league, may
    have to wait for its draft, which has a date, when its settings are not those of the
    leagues seen to take no add before it."""
    return (
        f"The league's {season} draft is not over, and Sleeper does not document whether this "
        "league takes adds before it, so these moves may have to wait for it."
    )


def no_date(season: str) -> str:
    """Why the moves of a league renewed for `season`, such as a dynasty or keeper league, may
    not be open yet, when its draft of that season has no date set: Sleeper's help pages say
    that moves before a draft need a setting of the league's only once the draft is scheduled,
    and that between seasons only its daily waiver settings apply, which its API does not
    document."""
    return (
        f"The league's {season} draft has no date set yet, and until it has one, Sleeper's help "
        "pages say only the league's daily waiver settings apply, which its API does not "
        "document, so these moves may not be open yet."
    )


def no_draft(season: str) -> str:
    """Why the moves of a league renewed for `season`, such as a dynasty or keeper league, may
    not be open yet, when it has no draft of that season listed: between seasons Sleeper's help
    pages say only its daily waiver settings apply, which its API does not document."""
    return (
        f"The league has no {season} draft listed, and Sleeper does not document whether this "
        "league takes adds between seasons, so these moves may not be open yet."
    )


def _names(players: Sequence[LineupPlayer]) -> str:
    *most, last = [player.name for player in players]
    return f"{', '.join(most)} and {last}" if most else last


# Said after either line on a roster that locks, above the moves, which count nobody on reserve.
ROOM_NOT_COUNTED = "These moves do not count the roster room that coming off reserve takes."

# Said instead where the moves count it, for players who come off reserve in full next week.
ROOM_COUNTED = (
    "These moves count the roster spot that coming off reserve takes, from the next week on."
)


def roster_locked(players: Sequence[LineupPlayer]) -> str:
    """Why a team can add and claim nobody for now: `players` are on its reserve list and no
    longer qualify for it."""
    one = len(players) == 1
    return (
        f"{_names(players)} {'is' if one else 'are'} on reserve and no longer "
        f"{'qualifies' if one else 'qualify'} for it, so Sleeper locks your roster: nobody can be "
        f"added or claimed until {'he comes' if one else 'they come'} off it."
    )


def roster_will_lock(
    staying: Sequence[LineupPlayer], going: Sequence[LineupPlayer] = (), *, played: bool = False
) -> str:
    """Why a claim may not go through: `staying` are on the reserve list, and `going` move there in
    the moves listed, by a status that covers one week and is gone before a claim runs
    (`tags.lapsed`). `played` says that one of the pickups has played this week, and so has to wait.
    The Wednesday is named only where each of them is listed Out, since Sleeper's help page says of
    no other status when it goes."""
    where = []
    if staying:
        where.append(f"{_names(staying)} {'is' if len(staying) == 1 else 'are'} on reserve")
    if going:
        goes = "goes" if len(going) == 1 else "go"
        where.append(f"{_names(going)} {goes} to reserve in the moves below")
    players = (*staying, *going)
    one = len(players) == 1
    out = all((player.injury_status or "").casefold() == "out" for player in players)
    when = "early on the Wednesday after it" if out else "soon after it"
    if played:
        when += ", about when a claim for a pickup who has already played can first run"
    return (
        f"{' and '.join(where)} by an injury tag for one week, which should go {when}. Unless a "
        f"new tag lets {'him' if one else 'them'} stay there, Sleeper then locks your roster: "
        f"nobody can be added or claimed until {'he comes' if one else 'they come'} off reserve."
    )


# What the baseline's projections are slow to notice. The usage model has its own below.
ROLE_NOTE = (
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players."
)

# How a player's worth as cover for an injury is counted.
COVER_NOTE = (
    "In each week after this one, a quarterback, running back, receiver, tight end or "
    "individual defender in your lineup misses his game about 1 time in 18 a week ahead and "
    "about 1 in 4 three months ahead, and a kicker about 1 in 70 and 1 in 8, whatever the "
    "reason, as measured on past seasons. A move's points count what your bench saves when "
    "that happens, so a drop who would fill in costs points and a pickup who would sit can add "
    "them. Players missing the same week are counted together, however many there are, or two "
    "at a time in a league whose flex slots overlap. A team defense always plays, so it never "
    "counts as cover."
)

# Sleeper asks for the credit in the last line wherever its trending data is shown.
NOTES = (
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown, counting what your bench saves when a starter misses a game. The moves "
    "fit on your roster together: each is counted with the moves above it made first, so no "
    "two drop the same player or fill the same open roster spot, and a move that no longer "
    "adds points once they are made is left out.",
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, except a stash in a dynasty league, so no move is a normal "
    "result.",
    COVER_NOTE,
    "A bid is a rule of thumb from the size of the gain this season: at most half of the "
    "budget you have left, or all of it in the league's last week, since the budget is taken "
    "to start again each season, which Sleeper leaves to the commissioner. Each move's bid is "
    "from your whole budget, so together they can come to more than you have, since not "
    "every claim wins. Sleeper's help pages say it settles the claimed players from the "
    "highest bid down, and that a claim is invalid when you do not have enough budget for "
    "it. So a move lower in this list that bids more than one above it is settled first. A "
    "bid is at most a dollar over the most any other team with players and a manager has "
    "left, from Sleeper's own figure for what each team has used. It knows nothing about the "
    "seasons after this one. Each bid's line says how it compares with this season's claims "
    "in your league that another team also bid on, at the player's position once it has 5 "
    "of them, or else at any position, but the bid does not change with them. A bid equal to "
    "a winning bid does not count as beating it, since Sleeper's transactions do not say how "
    "a tie was settled.",
    "In a league without a waiver budget, each move says where you stand in Sleeper's "
    "waiver order and how many of this season's claims at the player's position, or at any "
    "position, had another team claiming the same player. Sleeper's help pages say that "
    "with rolling waivers a claim can lower your rank for later claims. Its API does not "
    "say which kind of order a league uses.",
    ROLE_NOTE,
    "Trending adds: Sleeper.",
)


def checks(places: Places) -> str:
    """What the backtest covers here. It grades projections and start/sit calls, not waiver
    moves. It is named as `places` names it: a command, or a page."""
    return (
        f"These figures are estimates. {capital(places.backtest)} checks the projections "
        "behind them against past seasons, but not the waiver percentages or the bids."
    )


# The command line's note on what the backtest covers.
CHECKS = checks(COMMANDS)


def _footnotes(places: Places) -> tuple[str, ...]:
    return (*NOTES[:2], checks(places), *NOTES[2:])


# Every note in the order the command line shows it, without the credit for the statistics.
FOOTNOTES = _footnotes(COMMANDS)

# The note on a change of role when the usage model made the projections, in place of
# `ROLE_NOTE`. The model reads snap counts and injury statuses, so it sees a new role
# sooner, but it hands on only part of an absent teammate's chances.
MODEL_ROLE_NOTE = (
    "The projections hand on only part of the chances of a teammate ruled out by his "
    "injury status, the share players usually take, so they can be slow to notice a role "
    "that opens in full, which is often why a player is being added. Check the news on the "
    "most-added players."
)


def footnotes_for(source: ProjectionSource, places: Places) -> tuple[str, ...]:
    """The waiver notes, with what the source of the projections is slow to notice, and the
    backtest named as `places` names it."""
    footnotes = _footnotes(places)
    if not isinstance(source, UsageModel):
        return footnotes
    return tuple(MODEL_ROLE_NOTE if note == ROLE_NOTE else note for note in footnotes)


@dataclass(frozen=True)
class TeamWaivers:
    entry: LeagueLineup
    # None when the user has no team in the league.
    advice: WaiverAdvice | None
    # Whether the team's heading names the report's week: not between seasons, in a league
    # with no week to look at.
    dated: bool = True


@dataclass(frozen=True)
class WaiverReport:
    season: int
    # None between seasons, in leagues with no week to look at.
    week: int | None
    teams: Sequence[TeamWaivers]
    # The notes, in the order they are shown, which depend on the source of the projections.
    notes: Sequence[str] = FOOTNOTES
    # What to say of the projections while nflverse has no statistics of the season yet.
    season_notes: Sequence[str] = ()


def weeks_label(weeks: Sequence[int], idle: Collection[int] = ()) -> str:
    """The weeks a report counts, as "weeks 15 to 17". Each of them is named, as "weeks 14, 16
    and 17", where one of `idle`, the weeks left that count nothing, falls between them."""
    if any(weeks[0] < week < weeks[-1] and week not in weeks for week in idle):
        return named_weeks(weeks)
    if len(weeks) == 1:
        return f"week {weeks[0]}"
    return f"weeks {weeks[0]} to {weeks[-1]}"


def _to_reserve(target: Target) -> str:
    """The players a move sends to reserve first, as the reports name them."""
    *most, last = [describe(player) for player in target.to_reserve]
    return f"{', '.join(most)} and {last}" if most else last


def describe_move(target: Target) -> str:
    add = f"Add {describe(target.player)}"
    if target.to_reserve:
        return f"{add}, move {_to_reserve(target)} to reserve first"
    return f"{add}, drop {describe(target.drop)}" if target.drop else add


def verdict(target: Target) -> str:
    if target.stash and not target.weeks:
        return f"stash for later seasons, {target.later:+.1f}"
    if target.stash:
        return (
            f"stash for later seasons, {target.later:+.1f} after this season and "
            f"{target.gain:+.1f} points in it"
        )
    found = f"{target.gain:+.1f} points, {percent(target.chance)} to add points"
    if target.later:
        found += f"; {target.later:+.1f} after this season"
    return found


# Why a bid in the league's last week can be over half of the budget left.
LAST_WEEK_BID = (
    "No week of the league's season is left after this one, and the waiver budget is taken to "
    "start again each season, so the bid is not held to half of what you have left."
)


def guillotine_last_bid(last: int) -> str:
    """Why a bid can be over half of the budget left in a league that cuts a team each week,
    whose last two teams play in week `last`."""
    return (
        f"This league cuts a team each week, and its last two teams play in week {last}. No "
        "week of its season is left after that one, and the waiver budget is taken to start "
        "again each season, so the bid is not held to half of what you have left."
    )


# How many weeks after the next cut's are named one by one: more are given as a range.
NAMED_WEEKS = 3


def later_chances(
    weights: Mapping[int, float] | None, weeks: Sequence[int]
) -> tuple[int, list[tuple[int, float]]] | None:
    """In a league that cuts a team each week, the week of the next cut, the first `weights`
    gives, which counts in full, and each week of `weeks` after it with what it counts for.
    None where no week after it is counted, and in any other league."""
    if not weights:
        return None
    first = min(weights)
    later = [(week, weights[week]) for week in weeks if week > first and week in weights]
    return (first, later) if later else None


def rests_on_later_cuts(weights: Mapping[int, float] | None, weeks: Sequence[int]) -> bool:
    """Whether any of `weeks` counts at a chance to still be in that turns on a cut after the
    next one, which a best-ball league counts with the lineup the start/sit engine would set
    (`guillotine.BEST_BALL_LATER`): a week two or more after the next cut's, the first
    `weights` gives, that counts for something. The week right after it counts at the chance
    to survive the next cut alone, from each team's best lineup, and a week that counts
    nothing, as once the league is over, turns on no cut."""
    found = later_chances(weights, weeks)
    if found is None:
        return False
    first, later = found
    return any(week > first + 1 and chance > 0.0 for week, chance in later)


def chance_range(later: Sequence[tuple[int, float]], *, weeks: bool = True) -> str:
    """A team's chance over `later`, its weeks with their chances, from its first to its last:
    "from 88% in week 3 to 6% in week 17", or "7% in weeks 16 and 17" where they read alike.
    Without `weeks` the weeks are left out, for where they are said already. A chance that is
    settled reads 0% or 100%, as on the playoffs page (`chance_text`)."""
    (first, high), (last, low) = later[0], later[-1]
    if chance_text(high) == chance_text(low):
        if not weeks:
            return chance_text(high)
        if first == last:
            return f"{chance_text(high)} in week {first}"
        joined = "and" if len(later) == 2 else "to"  # noqa: PLR2004 - two weeks are joined
        return f"{chance_text(high)} in weeks {first} {joined} {last}"
    if not weeks:
        return f"from {chance_text(high)} to {chance_text(low)}"
    return f"from {chance_text(high)} in week {first} to {chance_text(low)} in week {last}"


def chances_in_weeks(later: Sequence[tuple[int, float]]) -> str:
    """Each week's chance, as "81% in week 10, 63% in week 11 and 40% in week 12", or with
    more than `NAMED_WEEKS` weeks, or where every week's reads alike, as `chance_range` gives
    it."""
    if len(later) > NAMED_WEEKS or len({chance_text(chance) for _, chance in later}) == 1:
        return chance_range(later)
    named = [f"{chance_text(chance)} in week {week}" for week, chance in later]
    return f"{', '.join(named[:-1])} and {named[-1]}"


def still_in_line(weights: Mapping[int, float] | None, weeks: Sequence[int]) -> str | None:
    """How the weeks after the next cut's count, in a league that cuts a team each week.
    None where none of `weeks` is after it, and in any other league."""
    found = later_chances(weights, weeks)
    if found is None:
        return None
    first, later = found
    return (
        f"This league cuts the lowest score each week, so each week after week {first} counts "
        f"at the chance your team is still in then: {chances_in_weeks(later)}."
    )


def unread_line(week: int | None) -> str | None:
    """Why each week after `week` counts in full in a league that cuts a team each week, when
    Sleeper did not give the matchups of `week`. None without a `week`."""
    if week is None:
        return None
    return (
        f"This league cuts the lowest score each week, but Sleeper did not give week {week}'s "
        "lineups and points, so the chance that a team is still in after it is not known, and "
        "each week after it counts in full."
    )


def _ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:  # noqa: PLR2004 - the teens all take "th"
        return f"{number}th"
    return f"{number}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th') }"


def _claims_label(past: PastClaims) -> str:
    return f"{past.position} claims" if past.position else "claims at any position"


def _compared(amount: int, past: PastClaims | None) -> str | None:
    """How a bid compares with the league's contested claims this season."""
    if past is None or not past.bids:
        return None
    return (
        f"Of the {past.contested} {_claims_label(past)} this season that another team also "
        f"bid on, ${amount} would have beaten the winning bid in {past.beaten(amount)}. The "
        f"dearest went for ${max(past.bids)}."
    )


def describe_priority(target: Target) -> str | None:
    """Where the team stands in the waiver order, and how often the league's claims this
    season met another team's, in a league without a budget."""
    found = []
    if (priority := target.priority) is not None:
        found.append(f"Your waiver priority is {_ordinal(priority.position)} of {priority.teams}.")
    if (past := target.past) is not None:
        found.append(
            f"Of the {past.claims} {_claims_label(past)} this season, {past.contested} had "
            "another team claiming the same player."
        )
    return " ".join(found) or None


def describe_bid(
    target: Target, budget_left: int | None, last_two: int | None = None
) -> str | None:
    """The bid's line, or in a league without a budget the line on the waiver order.

    `last_two` is the week the last two teams play in a league that cuts a team each week,
    where that makes the week looked at the league's last, as `WaiverAdvice` has it.
    """
    bid = target.bid
    if budget_left is None:
        return describe_priority(target)
    if bid is None:
        return None
    if budget_left == 0:
        return "Suggested bid: $0, because your budget is spent."
    # Every move bids from the whole budget left, the moves below the first too: not every
    # claim wins, and the notes say once that the bids can come to more than it.
    found = [f"Suggested bid: ${bid.amount} of the ${budget_left} you have left."]
    if bid.over_half:
        found.append(LAST_WEEK_BID if last_two is None else guillotine_last_bid(last_two))
    # Only teams with players and a manager are counted. One Sleeper shows without players,
    # as it does a team out of a league that drops a team each week, and one nobody manages
    # can have more left, but neither can bid.
    if bid.rival == 0:
        found.append("No other team with players and a manager has any budget left.")
    elif bid.rival is not None:
        found.append(f"No other team with players and a manager has more than ${bid.rival} left.")
    if compared := _compared(bid.amount, target.past):
        found.append(compared)
    return " ".join(found)


def describe_watched(watched: Watched) -> str:
    return f"{watched.adds:,} adds in the last {TRENDING_HOURS} hours. {watched.why}"


def heading(advice: WaiverAdvice) -> str:
    """What the list of targets is, or would be: for which weeks, or for the seasons after."""
    if advice.over is not None:
        return "Stashes for later seasons"
    if not advice.weeks:
        return "Waiver targets"
    return f"Waiver targets for {weeks_label(advice.weeks, advice.idle)}"


def _target_reasons(target: Target, budget_left: int | None, last_two: int | None) -> list[str]:
    bid = describe_bid(target, budget_left, last_two)
    return [*([bid] if bid else []), *target.reasons]


def card_reasons(target: Target, budget_left: int | None, last_two: int | None = None) -> list[str]:
    """The lines on a target's card, on the HTML page and in the web app, after the one that names
    the drop, where there is one. A card is headed with the pickup alone, so who has to move to
    reserve for him comes first."""
    first = [f"Move {_to_reserve(target)} to reserve first."] if target.to_reserve else []
    return [*first, *_target_reasons(target, budget_left, last_two)]


# What the targets are, above them.
INTRO = (
    "The points each move adds to your best lineup with the moves above it made, and the "
    "probability that it adds any."
)
DYNASTY_INTRO = (
    "The points each move adds to your best lineup this season with the moves above it made "
    "and the probability that it adds any, what it adds after this season, and the stashes "
    "for later seasons."
)

STASHES_INTRO = "What each move adds in those seasons, with the moves above it made."


def _figures(advice: WaiverAdvice) -> str:
    if advice.over is not None:
        return STASHES_INTRO
    return DYNASTY_INTRO if advice.counts_later else INTRO


def _above(advice: WaiverAdvice) -> list[str]:
    """What is said above the moves, where the report says so: which seasons and weeks count,
    where not every one left does, why the moves may have to wait, and that the roster locks."""
    room = ROOM_COUNTED if advice.lock_counted else ROOM_NOT_COUNTED
    lock = f"{advice.lock} {room}" if advice.lock is not None else None
    lines = (advice.over, idle_line(advice.idle), advice.caution, lock)
    return [line for line in lines if line is not None]


def intro(advice: WaiverAdvice) -> str:
    """What the figures beside each target are, after what is said above the moves."""
    return " ".join((*_above(advice), _figures(advice)))


def no_move(advice: WaiverAdvice) -> str:
    """Why there are no targets, after the line on a roster that locks, which can be why."""
    if advice.note is not None:
        return advice.note
    if advice.over is not None:
        found = NO_DROP if advice.held else NO_STASH
    else:
        found = NO_MOVE if advice.lock is None else NO_MOVE_LOCKED
    unread = unread_line(advice.unread_week)
    lines = (advice.over, idle_line(advice.idle), unread, advice.lock, found)
    return " ".join(line for line in lines if line is not None)


def _capped(note: str, cap: int | None) -> str:
    """A note on the later values, with the cap on the seasons counted where one is set."""
    if cap is None:
        return note
    seasons = "season" if cap == 1 else "seasons"
    return f"{note} The later values count up to {cap} {seasons} after this one."


def dynasty_note(cap: int | None) -> str:
    """The dynasty note, with the cap on the seasons counted where one is set."""
    return _capped(DYNASTY_NOTE, cap)


def _stashes_note(advice: WaiverAdvice) -> str:
    """How the stashes are counted where only the seasons to come count, and why they have no
    bid. The line above them names the seasons counted."""
    note, no_bid = (OUT_STASHES_NOTE, OUT_NO_BID) if advice.in_season else (STASHES_NOTE, NO_BID)
    return note if advice.budget_left is None else f"{note} {no_bid}"


def league_note(league: League, advice: WaiverAdvice) -> str | None:
    """What the targets leave out, or count, in a league whose rosters carry over, or how
    their weeks count in a league that cuts a team each week, and in a best-ball one what the
    chances to still be in rest on, where a week turns on a cut after the next one."""
    if advice.over is not None:
        return _stashes_note(advice)
    if advice.counts_later:
        return dynasty_note(advice.later_cap)
    if (unread := unread_line(advice.unread_week)) is not None:
        return unread
    if (line := still_in_line(advice.weights, advice.weeks)) is not None:
        later = bool(league.settings.best_ball) and rests_on_later_cuts(
            advice.weights, advice.weeks
        )
        return f"{line} {BEST_BALL_LATER}" if later else line
    return KEEPER_NOTE if league.settings.type in KEEPER_TYPES else None


def _text_team(team: TeamWaivers, week: int | None) -> str:
    lines = [team_title(team.entry, week if team.dated else None)]
    advice = team.advice
    if advice is None:
        return "\n".join([*lines, "  You have no team in this league."])
    if not advice.targets:
        lines.append(f"  {no_move(advice)}")
    else:
        lines += [f"  {line}" for line in _above(advice)]
        lines.append(f"  {heading(advice)}")
        for rank, target in enumerate(advice.targets, start=1):
            lines.append(f"    {rank}. {describe_move(target)}: {verdict(target)}")
            lines += [
                f"         - {reason}"
                for reason in _target_reasons(target, advice.budget_left, advice.last_two)
            ]
        if note := league_note(team.entry.league, advice):
            lines.append(f"  {note}")
    if advice.watched:
        lines.append("  Most added on Sleeper and free in this league")
        lines += [
            f"    {describe(watched.player)}: {describe_watched(watched)}"
            for watched in advice.watched
        ]
    return "\n".join(lines)


def render_text(report: WaiverReport) -> str:
    """The waiver targets for the terminal."""
    sections = [_text_team(team, report.week) for team in report.teams]
    notes = "\n".join((*report.notes, *report.season_notes, ATTRIBUTION))
    return "\n\n".join([*sections, notes])


def _html_target(rank: int, target: Target, advice: WaiverAdvice) -> str:
    tags = [html_tag("Trending", "new")] if target.adds is not None else []
    figures = f'<span class="figures">{escape(verdict(target))}</span>'
    drop = f"Drop {describe(target.drop)}." if target.drop else None
    lines = card_reasons(target, advice.budget_left, advice.last_two)
    reasons = [*([drop] if drop else []), *lines]
    return html_card(f"Add {rank}", html_player(target.player, tags) + figures, reasons)


def _html_watched(watched: Watched) -> str:
    body = html_player(watched.player, []) + html_figures(watched.player, "")
    return html_card("Trending", body, [describe_watched(watched)])


def renewed_in(league: League) -> str:
    """What the HTML page says above the waiver targets of `league`, under the lineup of the
    league it was renewed from."""
    return f"In the renewed league, {league.name} ({league.season}):"


def html_section(league: League, advice: WaiverAdvice, *, renewed: bool = False) -> str:
    """A team's waiver targets, to go under its lineup on the HTML page. With `renewed` they
    are those of `league`, which the lineup's league was renewed as."""
    parts = [f"<p>{html_prose(renewed_in(league))}</p>"] if renewed else []
    parts.append(f"<h3>{heading(advice)}</h3>")
    if not advice.targets:
        parts.append(f"<p>{html_prose(no_move(advice))}</p>")
    else:
        parts.append(f'<p class="soft">{html_prose(intro(advice))}</p>')
        parts += [
            _html_target(rank, target, advice)
            for rank, target in enumerate(advice.targets, start=1)
        ]
        if note := league_note(league, advice):
            parts.append(f'<p class="soft">{html_prose(note)}</p>')
    if advice.watched:
        parts.append("<h3>Most added on Sleeper and free in this league</h3>")
        parts += [_html_watched(watched) for watched in advice.watched]
    return "\n".join(parts)
