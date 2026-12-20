"""Where the owner takes the next step with a bet in the log.

Some lines about the log are read both on the command line and in the web app, such as
the report's closing-line value and what a parlay still needs before it can get a closing
price. Each names the next step as the place it is read has it: a command to run, or a
button or a form on the web app's Bets page.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Steps:
    """How each next step with a bet in the log is taken, where the owner reads about it.

    Each one starts a sentence, which the line it is used in ends.
    """

    # Reads the closing prices of the open bets about to kick off. It starts a sentence
    # such as "… within an hour of kickoff to read its closing price."
    close: str
    # The same with the player props, which are read one game at a time and cost more.
    close_props: str
    # Matches a parlay's legs still unmatched. It starts "… so it can get a closing price."
    match_rest: str
    # What a bet needs before it can get a closing price, ending the report's line that
    # no open bet can be given one: "that takes …".
    needs: str


# On the command line, each step is a command.
COMMANDS = Steps(
    close="Run `sportstools bets close`",
    close_props="Run `sportstools bets close --props`",
    match_rest="Add the rest with `sportstools bets leg`",
    needs=(
        "a moneyline, a spread, a total or a player prop matched to its game, with --game or "
        "`sportstools bets link`, or a parlay whose legs are matched with `sportstools bets leg`"
    ),
)
