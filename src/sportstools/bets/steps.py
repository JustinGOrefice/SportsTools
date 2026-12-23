"""Where the owner takes the next step with a bet in the log.

Some lines about the log are read both on the command line and in the web app, such as
the report's closing-line value, what a parlay still needs before it can get a closing
price and the year's record of bets still open. Each names the next step as the place it
is read has it: a command to run, or a button or a form on the web app's Bets page.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Steps:
    """How each next step with a bet in the log is taken, where the owner reads about it.

    Each one starts a sentence, which the line it is used in ends, unless its comment says
    it is a sentence of its own or does not start one.
    """

    # Reads the closing prices of the open bets about to kick off. It starts a sentence
    # such as "… within an hour of kickoff to read its closing price."
    close: str
    # The same with the player props and alternate lines, which are read one game at a
    # time and cost more.
    close_props: str
    # Matches a parlay's legs still unmatched. It starts "… so it can get a closing price."
    match_rest: str
    # What a bet needs before it can get a closing price, ending the report's line that
    # no open bet can be given one: "that takes …".
    needs: str
    # Records how the bets still open ended, a sentence of its own after the year's record
    # says how many there are.
    settle: str
    # Corrects a detail of a bet, such as its pick. It follows "correct it with".
    correct: str


# On the command line, each step is a command.
COMMANDS = Steps(
    close="Run `sportstools bets close`",
    close_props="Run `sportstools bets close --props`",
    match_rest="Add the rest with `sportstools bets leg`",
    needs=(
        "a moneyline, a spread, a total, an alternate line or a player prop matched to its "
        "game, with --game or `sportstools bets link`, or a parlay whose legs are matched with "
        "`sportstools bets leg`"
    ),
    settle="`sportstools bets settle` records how each one ended.",
    correct="`sportstools bets edit`",
)
