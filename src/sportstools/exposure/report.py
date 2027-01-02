"""What rides on each game this week, as text for the terminal.

The web service takes its words from here too, so the app says what the terminal says.

Everything shown comes from the owner's leagues, opponents included, and from his bet log,
so the output is real league and betting data and belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import tzinfo

from sportstools.bets.bankroll import HELPLINE
from sportstools.bets.models import Bet
from sportstools.bets.report import bet_lines, count, open_line, pick
from sportstools.bets.steps import COMMANDS, Steps
from sportstools.exposure.tally import (
    Exposure,
    GameStakes,
    PlayerStakes,
    Spanning,
    Stake,
    Unstarted,
)
from sportstools.lineup.matchup import Basis
from sportstools.lineup.matchup_report import UNREAD
from sportstools.lineup.report import describe, percent
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.promos.report import money, when

GAMES = "Games still to finish"
PLAYERS = "Players in more than one lineup or bet, and props on players in no lineup"
OTHER_BETS = "Open bets on no game above"
LEFT_OUT = "Leagues left out"

NO_GAMES = (
    "Nothing rides on a game still to finish: no starter of yours or your opponents' has "
    "points to come, and no open bet is on one."
)
NO_BETS = "No bets are open."


@dataclass(frozen=True)
class Pointers:
    """What the notes send the owner to: a command, or a tab or a form of the web app.

    Each one ends or starts a sentence of a note, as its comment says.
    """

    # Says whether to change a lineup, the subject of "… may change yours."
    lineup: str
    # Counts the chance to win a matchup, ending "as … counts it" and "the reason … gives".
    matchup: str
    # A prop that names its player, the subject of "… counts on him too".
    named_prop: str
    # How a prop logged without its player is given one, a sentence or two of its own.
    name_player: str


# The command line's, which names its commands and options.
COMMAND_LINE = Pointers(
    lineup="`start-sit`",
    matchup="`matchups`",
    named_prop="A prop logged with `--player`",
    name_player="`bets player` names the player of a prop logged without one.",
)

# The Exposure page's, which names a league's tabs and the Bets page's forms. The forms that
# match a bet or name its player are offered only until its game kicks off, and the one that
# corrects it always is.
PAGE = Pointers(
    lineup="Each league's Lineup tab",
    matchup="the league's Matchup tab",
    named_prop="A prop that names its player",
    name_player=(
        "On the Bets page, a prop logged without its player is given one as it is matched to "
        "its game, or with Name its player once it is, until its game kicks off. After that, "
        "Correct bet names the player."
    ),
)


def _notes(pointers: Pointers) -> tuple[str, ...]:
    return (
        "Your lineups and your opponents' count as they are set now. "
        f"{pointers.lineup} may change yours.",
        "Each starter counts for the points he still has to score under that league's "
        "scoring: his projection, or in a game that is on, the share of it for the time left, "
        f"as {pointers.matchup} counts it. A starter on a bye, ruled out or without an NFL team "
        "is left out, and so is a game that is over.",
        f"A league is left out for the reason {pointers.matchup} gives, or because Sleeper did "
        "not give its matchups.",
        "The two chances after a starter's points are your chance to win that matchup if he "
        "scores one spread below his points and one spread above them, the spread the chance "
        "to win counts for him. The further apart they are, the more his score moves the "
        "matchup, and the starters who move it most come first.",
        "A bet counts on a game that kicks off on the bet's day when every team its game names "
        "plays in it. One on a game that is over, on another week or sport, or logged without "
        "a kickoff, is listed apart. To win is the profit a bet pays, without the stake back.",
        "A bet across more than one game, such as a parlay, counts whole on each of its games "
        "still to finish, since losing any leg loses it all. A parlay's legs say which games "
        "those are once they are matched. Otherwise every team its game names must play this "
        "week, and it must kick off on the day of one of its games. Its money is counted apart "
        "from the game's own bets, and once in the open bets above.",
        f"{pointers.named_prop} counts on him too when he starts in one of the week's lineups "
        "in the bet's game, matched by his full name. A prop on a player in no lineup is "
        "listed under his name as well as on its game. A parlay is listed the same way under "
        "each player one of its matched legs is on, once, with its money apart from the bets on "
        f"him alone, since it is on every leg. {pointers.name_player}",
    )


# The notes as the command line prints them.
NOTES = _notes(COMMAND_LINE)


def heading(exposure: Exposure) -> str:
    return (
        f"Exposure in week {exposure.week} of {exposure.season}: what rides on each game, "
        "as the lineups are set and the bets stand"
    )


def _listing(items: Sequence[str]) -> str:
    """Items as a sentence lists them: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _points(stake: Stake) -> str:
    """What a starter still has to score in one league."""
    if stake.basis is Basis.UNPROJECTED:
        return "no projection"
    if stake.basis is Basis.LIVE:
        return f"{stake.so_far:.1f} scored and {stake.to_come:.1f} to come"
    return f"{stake.to_come:.1f}"


def _chances(stake: Stake) -> str:
    """The chance to win the matchup as a starter scores low and high, or in a league that cuts
    the lowest score each week, the chance to survive the week's cut.

    Empty without a swing, or when the two chances read the same, as in a matchup all but
    decided.
    """
    if stake.swing is None:
        return ""
    low, high = percent(stake.swing.low), percent(stake.swing.high)
    what = "chance to survive the cut" if stake.survival else "chance to win"
    return "" if low == high else f"{what} {low} to {high}"


def _in_league(stake: Stake) -> str:
    """What a starter has to score in one league, and how far it moves the matchup there."""
    chances = _chances(stake)
    text = f"{_points(stake)} in {stake.league}"
    return f"{text} ({chances})" if chances else text


def _by_player(held: Sequence[Stake]) -> list[str]:
    """Each player on one side of a game, with what he has to score in each league."""
    grouped: dict[str, list[Stake]] = {}
    for stake in held:
        grouped.setdefault(stake.player.player_id, []).append(stake)
    return [
        f"{describe(group[0].player)}: " + _listing([_in_league(stake) for stake in group])
        for group in grouped.values()
    ]


def game_title(stakes: GameStakes, zone: tzinfo | None) -> str:
    game = stakes.game
    teams = f"{game.away} at {game.home}"
    if stakes.on:
        return f"{teams}, on now"
    return teams if game.kickoff is None else f"{teams}, {when(game.kickoff, zone)}"


def game_lines(stakes: GameStakes, zone: tzinfo | None) -> list[str]:
    """One game: the starters for and against the owner, and his bets on it."""
    lines = [game_title(stakes, zone)]
    if stakes.mine:
        lines.append(f"  For you: {stakes.mine_to_come:.1f} points to come")
        lines += [f"    {line}" for line in _by_player(stakes.mine)]
    if stakes.theirs:
        lines.append(f"  Against you: {stakes.theirs_to_come:.1f} points to come")
        lines += [f"    {line}" for line in _by_player(stakes.theirs)]
    if stakes.bets:
        lines.append(
            f"  Open bets: {money(stakes.staked)} of your own money, to win {money(stakes.to_win)}"
        )
        lines += [f"    #{bet.id} {pick(bet)}" for bet in stakes.bets]
    if stakes.spanning:
        lines.append(
            f"  Bets across more than one game: {money(stakes.spanning_staked)} of your own "
            f"money, to win {money(stakes.spanning_to_win)} if every leg wins"
        )
        lines += [f"    {_spanning(item)}" for item in stakes.spanning]
    return lines


def _spanning(item: Spanning) -> str:
    """A bet across more than one game, with every game of the week it spans, and how many of
    a parlay's legs are on none of them or are still to be matched."""
    across = [f"{game.away} at {game.home}" for game in item.games]
    if item.elsewhere:
        across.append(f"{count(item.elsewhere, 'leg')} on no NFL game this week")
    if item.unmatched:
        across.append(f"{count(item.unmatched, 'leg')} not matched to a game")
    return f"#{item.bet.id} {pick(item.bet)}, across {_listing(across)}"


def _leagues(held: Sequence[Stake]) -> str:
    """Each league a player starts in, with his points and the chances there."""
    return _listing([f"{stake.league} ({_both(stake)})" for stake in held])


def _both(stake: Stake) -> str:
    chances = _chances(stake)
    return f"{_points(stake)}; {chances}" if chances else _points(stake)


def player_line(stakes: PlayerStakes) -> str:
    """A player in more than one place: where he starts for the owner and against him, the
    props on him and the parlays with a leg on him."""
    sides = []
    if stakes.mine:
        sides.append(f"for you in {_leagues(stakes.mine)}")
    if stakes.theirs:
        sides.append(f"against you in {_leagues(stakes.theirs)}")
    sides += _bets_on_him(stakes)
    return f"{describe(stakes.player)}: {'; '.join(sides)}"


def unstarted_line(item: Unstarted) -> str:
    """A player in no lineup, with the props on him in one game and the parlays with a leg on
    him there."""
    game = f"{item.game.away} at {item.game.home}"
    return f"{item.name}, in no lineup, in {game}: {'; '.join(_bets_on_him(item))}"


def _bets_on_him(stakes: PlayerStakes | Unstarted) -> list[str]:
    """The props on a player, and apart from them the parlays with a leg on him, whose money is
    not on him alone."""
    said = []
    if stakes.bets:
        said.append(
            f"{count(len(stakes.bets), 'open bet')} on him ({_numbers(stakes.bets)}): "
            f"{money(stakes.staked)} of your own money, to win {money(stakes.to_win)}"
        )
    if stakes.parlays:
        whose = "its" if len(stakes.parlays) == 1 else "their"
        said.append(
            f"{count(len(stakes.parlays), 'open parlay')} with a leg on him "
            f"({_numbers(stakes.parlays)}): {money(stakes.parlays_staked)} of your own money on "
            f"all {whose} legs, to win {money(stakes.parlays_to_win)} if every leg wins"
        )
    return said


def _numbers(bets: Sequence[Bet]) -> str:
    return _listing([f"#{bet.id}" for bet in bets])


def _unread(exposure: Exposure) -> bool:
    """Whether a league was left out because Sleeper did not give its matchups, so that what rides
    on a game there, and who starts, is not known."""
    return any(item.reason == UNREAD for item in exposure.left_out)


def sections(exposure: Exposure, *, steps: Steps) -> list[tuple[str, list[str]]]:
    """Each section with something in it: its title, and its lines, indented as an outline.

    An open bet with a step still to take names it as `steps` does: a command, or the web
    app's Bets page.
    """
    now = exposure.generated
    zone = now.tzinfo
    found = []
    if exposure.games:
        found.append((GAMES, [line for game in exposure.games for line in game_lines(game, zone)]))
    unstarted = () if _unread(exposure) else exposure.unstarted
    if exposure.players or unstarted:
        found.append(
            (
                PLAYERS,
                [player_line(player) for player in exposure.players]
                + [unstarted_line(item) for item in unstarted],
            )
        )
    if other := exposure.other_bets:
        found.append(
            (OTHER_BETS, [line for bet in other for line in bet_lines(bet, now, steps=steps)])
        )
    if exposure.left_out:
        found.append((LEFT_OUT, [f"{item.league}: {item.reason}" for item in exposure.left_out]))
    return found


def remarks(exposure: Exposure) -> list[str]:
    """What to say about the week as a whole, under the heading."""
    lines = []
    if not exposure.games and not _unread(exposure):
        lines.append(NO_GAMES)
    if exposure.open_bets is not None:
        lines.append(open_line(exposure.open_bets) or NO_BETS)
    return lines


def survival_note(pointers: Pointers) -> str:
    """What the two chances are in a league that cuts the lowest score each week."""
    return (
        "In a league that cuts the lowest score each week, the two chances are your chance to "
        f"survive the week's cut, as {pointers.matchup} counts it, and only your own starters "
        "are listed, since no one team is your opponent there."
    )


def notes(exposure: Exposure, pointers: Pointers) -> list[str]:
    """The notes under the report, sending the owner where `pointers` says: a command, or a
    tab or a form of the web app. A league that cuts the lowest score each week, with a
    starter listed, adds what the chances are there."""
    lines = list(_notes(pointers))
    if any(stake.survival for game in exposure.games for stake in game.mine):
        lines.append(survival_note(pointers))
    if exposure.source_note:
        lines.append(exposure.source_note)
    lines += [*exposure.season_notes, ATTRIBUTION]
    if exposure.open_bets:
        lines.append(HELPLINE)
    return lines


def render_text(exposure: Exposure) -> str:
    parts = [heading(exposure)]
    if said := remarks(exposure):
        parts.append("\n".join(said))
    parts += [
        "\n".join([title, *(f"  {line}" for line in lines)])
        for title, lines in sections(exposure, steps=COMMANDS)
    ]
    return "\n\n".join(parts) + "\n\n" + "\n".join(notes(exposure, COMMAND_LINE))
