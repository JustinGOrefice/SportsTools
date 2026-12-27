"""Where the owner looks next among the league tools.

The league tools' notes are read both on the command line and in the web app, such as the
lineup's note that the backtest checks its figures. A note that sends the owner to another
tool names it as the place it is read has it: a command to run, or a page or a tab of the
web app.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Places:
    """Where each of the other league tools is, as a line read in one place names it.

    Each is the subject of a clause, such as "… checks them against past seasons", and
    `capital` starts a sentence with one.
    """

    # Replays past seasons and checks the projections and the start/sit calls against them.
    backtest: str
    # Says which bench player to start, from the projections.
    start_sit: str
    # Ranks the free agents.
    waivers: str
    # Lists each player's value in a league.
    values: str


# On the command line, each is a command.
COMMANDS = Places(
    backtest="`sportstools backtest`",
    start_sit="`sportstools start-sit`",
    waivers="`sportstools waivers`",
    values="`sportstools values`",
)

# In the web app, each is a page or a league's tab. The Backtest page runs the backtest with
# its defaults, which check what the notes say they check, and says itself when to run the
# command instead.
WEB_APP = Places(
    backtest="the Backtest page",
    start_sit="the league's Lineup tab",
    waivers="the league's Waivers tab",
    values="the league's Values tab",
)


def capital(place: str) -> str:
    """A place at the start of a sentence."""
    return place[:1].upper() + place[1:]
