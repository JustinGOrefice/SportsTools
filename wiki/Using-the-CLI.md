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
prices with the market. `bets check` says what one price you see in an app is worth. `bets` reports
on the bets you log, including returns and closing-line value. SportsTools does not access sportsbook accounts or place bets; enter and place each
bet yourself, in your own account.

## Backtests and maintenance

`backtest` replays past seasons to check projections and confidence figures. `refresh` updates
Sleeper's player list when due, `backup` archives local data, and `password` sets the web app's
password. Some commands need optional providers or paid data. See [Fantasy Football](Fantasy-Football),
[Betting](Betting), and [Data and Privacy](Data-and-Privacy) for details; the
[ROADMAP](https://github.com/JustinGOrefice/SportsTools/blob/main/ROADMAP.md) records source terms.

## Quick start

It needs [uv](https://docs.astral.sh/uv/), which installs Python 3.15 for the project.

```bash
uv sync                       # create .venv with the project and its dev tools
cp .env.example .env          # then set SLEEPER_USERNAME in .env
uv run sportstools leagues   # your leagues, with each one's starting slots and scoring
uv run sportstools lineup    # your current lineup and bench in every league
uv run sportstools projections   # projected points this week for each of your players
uv run sportstools start-sit     # who to start in each league, and what to change
uv run sportstools alerts        # starters on a bye, hurt or missing in the lineups you have set
uv run sportstools matchups      # the chance to win this week's matchup in each league
uv run sportstools playoffs      # the chance to make each league's playoffs and to win its title
uv run sportstools digest        # each league's week in a line: changes, chances and alerts
uv run sportstools exposure      # what rides on each game: your starters, your opponents' and your bets
uv run sportstools waivers       # the free agents worth picking up, and who to drop
uv run sportstools values        # each player's worth above a replacement player, by league
uv run sportstools trade --give A --get B  # what a trade does for both teams in it
uv run sportstools draft         # a draft as it is held: whose pick it is, and who is left
uv run sportstools age-curves    # fit again the age curves a dynasty league's values use
uv run sportstools review        # how the lineups you set did, week by week
uv run sportstools review draft  # how the picks you drafted have turned out
uv run sportstools review trades # what each side of your trades got afterwards
uv run sportstools review waivers  # what your pickups and drops did next, and what claims went for
uv run sportstools promos        # the best play for each sportsbook promotion you have
uv run sportstools smart-bets    # the prices at your books that beat the fair price
uv run sportstools check-estimate  # measure the estimate for a line with one side (spends credits)
uv run sportstools futures         # the competitions with futures, and which books price one
uv run sportstools bets check --help  # what one price in an app is worth, before you bet it
uv run sportstools bets report   # the return and closing-line value of the bets you log
uv run sportstools backup        # the bet log, promotions and bankroll rules in one dated archive
uv run sportstools refresh       # Sleeper's player list again, once the last fetch is a day old
uv run sportstools backtest      # how the projections and the confidence figures did on past weeks
scripts/serve.sh                  # the web app at http://127.0.0.1:8000 (needs Node.js)
uv run sportstools password       # set the password the web app asks for on your network
```

Every report, page and notification gives its times in Eastern time, whatever time zone the
computer or the server is set to, and a command that goes by today's date goes by the day
there. Only the [backups](Betting#backups) go by UTC.

`--league <id or part of the name>` shows one league, and the name's accents can be left out.
`--username` overrides the setting. `--week 15` on `projections`, `start-sit`, `waivers`, `values`, `trade`, `alerts`,
`matchups` and `exposure` looks at a later week, and on `review` at that week alone. Those eight
read each lineup as it is set now, so they refuse a week that is over, and an earlier season, and
point to `review`, which grades the lineups you set then. `playoffs` and `digest` look from
the week it is now, and refuse an earlier season the same way. `--season 2025` looks at
another season with `leagues`, `lineup` and `review`. `uv run sportstools --help` lists
everything.

After week 18 there is no week left to look at, so each of those ten commands says that the
regular season is over and names its review, such as `sportstools review --season 2026`, and
`lineup` says so above your teams. Asking for a week or for that season gets the same answer.
They look at week 1 of the next season once Sleeper's leagues have moved on to it, its
schedule is out and you have a league in it. From when Sleeper's leagues have moved on until
you have one in the new season, `leagues`, `lineup` and `review` say that you have none in it:
`--season 2026` shows the last one. The commands tell this from the season type Sleeper gives,
not from its week number, which may count the preseason's own weeks in August and could be any
number after week 18. A dynasty league's `values` and `trade` go on in place of this answer,
and count [the seasons to come](Fantasy-Football#between-seasons). So does its `waivers`, which says when
[moves open again](Fantasy-Football#waivers).

No week after a league's last week counts in it, but for a dynasty league's later values,
which take in the NFL's games to week 17 (see [Between seasons](Fantasy-Football#between-seasons)). Its last
week is the last week of its playoffs, from its settings, or week 17 where its settings don't
say when its playoffs end, as in a league without playoffs, which Sleeper gives 0 or nothing as
the week its playoffs start. In a [guillotine league](Fantasy-Football#guillotine-leagues), which cuts the
lowest score each week, it is the week its last two teams play, week 17 at the latest. From
the week after it, the weekly commands and pages count none of its weeks, apart from
`projections`, which projects any week asked for: the lineup commands say that its season is
over, `values` and `trade` count only the seasons to come in a dynasty league and nothing
in any other, and `waivers` says when moves open again. [The reviews](Fantasy-Football#review) grade no week
after it either. So week 18 counts in no league unless its settings put its playoffs in that
week. Before then `waivers`, `values` and `trade` leave out the weeks that can no longer bring a
team first, second or third place, as [Waivers](Fantasy-Football#waivers) says.

A league Sleeper lists as complete is over from then too, even before that last week, as a
guillotine league can be once it is down to its winner. `start-sit`, `alerts`, `matchups`
and the digest skip it with the words `waivers` uses, "This league's season is over: Sleeper
lists it as complete.", on the command line, on the HTML page and in the web app, a week picked
on the league's page included, and the alerts watch sends nothing for it. `values` and `trade`
count only the seasons to come in a dynasty league, as they do after its last week, with a
player's points a game from his games before this week, and nothing in any other league. After
its last week a league says when its season ended, as before, whatever Sleeper lists it as.
Every league of a season that is over is listed as complete, so [the reviews](Fantasy-Football#review) cannot
tell from that in which week such a league ended, and read it from its matchups instead.

Sleeper's documentation lists three season types, pre, regular and post. The commands read any
other type through the schedule, so any other word Sleeper uses between seasons gets the same
answer. They do take it that Sleeper says regular, with a week from 1 to 18, only from the
regular season's week 1 until it leaves week 18, pre only while the next season, its own or its
leagues', has its schedule out and has yet to begin, and post only while the season it gives is
the one just played. The player-list watch takes the word between seasons to be "off". Neither
that word nor how its week counts in the preseason is documented or has been seen yet.
