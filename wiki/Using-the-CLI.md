# Using the CLI

Every command prints a report to the terminal. Use `uv run sportstools --help` or
`uv run sportstools <command> --help` to see available options. Commands that read a league
can usually be limited with `--league <id or part of its name>`; `--username` overrides the
configured Sleeper username.

## Fantasy football

| Command | What it shows |
|---|---|
| `leagues`, `lineup` | Your leagues, settings and current lineups |
| `projections`, `start-sit` | Projected points and suggested lineup changes |
| `alerts` | Empty slots, starters on bye, ruled out, or questionable |
| `matchups`, `playoffs`, `digest` | Matchup and title chances, and a weekly summary |
| `waivers` | Free agents worth a claim and who to drop |
| `values`, `trade` | Player values and the effect of a trade you name |
| `draft` | A draft in progress and the players still available |
| `exposure` | Your starters, opponents' players and bets by game |
| `review` | How your lineups, picks, trades and waiver moves turned out |

## Promotions and bets

`promos` works out the best play for promotions you enter. `smart-bets` compares available
prices with the market. `bets` reports on the bets you log, including returns and closing-line
value. SportsTools does not access sportsbook accounts or place bets; enter and place each
bet yourself, in your own account.

## Backtests and maintenance

`backtest` replays past seasons to check projections and confidence figures. `refresh` updates
Sleeper's player list when due, `backup` archives local data, and `password` sets the web app's
password. Some commands need optional providers or paid data; consult the [README](https://github.com/JustinGOrefice/SportsTools/blob/main/README.md)
and [ROADMAP](https://github.com/JustinGOrefice/SportsTools/blob/main/ROADMAP.md) before enabling
those features.

## Dates and weeks

Reports use Eastern time. A command that follows today's date uses the date in Eastern time.
`--week N` asks supported weekly commands about a different week; `--season YYYY` selects a
season where supported. Each command's help gives its exact options and limits.
