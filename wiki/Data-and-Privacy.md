# Data and Privacy

SportsTools is for the owner's own leagues, promotions and bets. Its rules and the sources it
uses are recorded in [ROADMAP.md](https://github.com/JustinGOrefice/SportsTools/blob/main/ROADMAP.md).

## Sources and actions

- Sleeper is read through its documented, read-only API. SportsTools does not log in to
  Sleeper or change a lineup, roster or claim.
- Odds and projection sources are documented in the roadmap, with their licences and terms.
- SportsTools never logs in to a sportsbook, stores sportsbook credentials, or places a bet.
  You enter and place bets yourself in your own account.
- It is not a service for making bets on behalf of another person or managing multiple
  accounts at a sportsbook.

## Local and hosted data

Bet records, promotions, bankroll rules, backups, login settings and cached reports are kept
in the configured local data/cache directories or the server's protected data volume. They
are not intended to be committed to Git. The repository ignores local `.env` files and real
bet logs; only synthetic example files and fixtures belong in source control.

The hosted setup described in [Hosting](Hosting) is restricted to the owner's devices by
client certificates and a password. Do not expose the service as a public website.

## Terms and changes

Provider terms, licences and legal requirements can change. Read the relevant record in the
roadmap before adding a source or changing how data is used. If a source's terms do not allow
the proposed use, do not add it without the owner's decision.
