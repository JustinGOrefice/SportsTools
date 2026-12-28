# SportsTools

A personal fantasy football and sports betting assistant: start/sit and waiver calls for Sleeper leagues, and the best use of sportsbook promotions.

So far it reads your Sleeper leagues, projects each of your players' points under each
league's scoring, recommends who to start, with a confidence for each call, and ranks the
free agents worth picking up, with the player to drop where the roster is full. It flags
what a change before kickoff can still fix in the lineups you have set: a starter on a bye,
ruled out or questionable, and an empty slot. It gives the chance to win each week's
matchup, as you have set the lineup and with the start/sit changes, the chance to make each
league's playoffs and to win its title through its playoff bracket, and what rides on each
game across your lineups, your opponents' and your open bets. It values each player in each
league, weighs a trade you name for both teams in it, and follows a draft as it is held.
It looks back as well, and grades
the lineups you set, the picks you drafted, the trades you made and the players you picked
up and dropped. It also values the sportsbook promotions you enter and picks the best play
for each, lists the prices at your books that beat the fair price, and keeps a log of your
bets with their return and closing-line value. A backtest replays past seasons to check the
projections and the confidence figures. A web app shows most of it in a browser on your own
computer or, hosted, on your phone: the lineup and waiver calls, the lineup alerts, the
chance to win each matchup and each league's title, the player values and trades, what
rides on each game, the review of your season, the promotions, the smart bets, the bet log
and the backtest. It can also send the lineup alerts to your phone before each round of
kickoffs, and a weekly digest before each week's first game. [ROADMAP.md](ROADMAP.md) has
what's next, the plan, the phases and the legal and compliance rules that all work here
follows.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, the NFL,
nflverse, CollegeFootballData or CollegeBasketballData, and nothing in it is betting advice.
Sports betting is for people aged 21 and over. If gambling is a problem for you or someone
you know, call 1-800-GAMBLER.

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
uv run sportstools bets report   # the return and closing-line value of the bets you log
uv run sportstools backup        # the bet log, promotions and bankroll rules in one dated archive
uv run sportstools refresh       # Sleeper's player list again, once the last fetch is a day old
uv run sportstools backtest      # how the projections and the confidence figures did on past weeks
scripts/serve.sh                  # the web app at http://127.0.0.1:8000 (needs Node.js)
uv run sportstools password       # set the password the web app asks for on your network
```

Every report, page and notification gives its times in Eastern time, whatever time zone the
computer or the server is set to, and a command that goes by today's date goes by the day
there. Only the [backups](#backups) go by UTC.

`--league <id or part of the name>` shows one league, and `--username` overrides the
setting. `--week 15` on `projections`, `start-sit`, `waivers`, `values`, `trade`, `alerts`,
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
and count [the seasons to come](#between-seasons). So does its `waivers`, which says when
[moves open again](#waivers).

No week after a league's last week counts in it, but for a dynasty league's later values,
which take in the NFL's games to week 17 (see [Between seasons](#between-seasons)). Its last
week is the last week of its playoffs, from its settings, or week 17 where its settings don't
say when its playoffs end, as in a league without playoffs, which Sleeper gives 0 or nothing as
the week its playoffs start. In a [guillotine league](#guillotine-leagues), which cuts the
lowest score each week, it is the week its last two teams play, week 17 at the latest. From
the week after it, the weekly commands and pages count none of its weeks, apart from
`projections`, which projects any week asked for: the lineup commands say that its season is
over, `values` and `trade` count only the seasons to come in a dynasty league and nothing
in any other, and `waivers` says when moves open again. [The reviews](#review) grade no week
after it either. So week 18 counts in no league unless its settings put its playoffs in that
week.

A league Sleeper lists as complete is over from then too, even before that last week, as a
guillotine league can be once it is down to its winner. `start-sit`, `alerts`, `matchups`
and the digest skip it with the words `waivers` uses, "This league's season is over: Sleeper
lists it as complete.", on the command line, on the HTML page and in the web app, a week picked
on the league's page included, and the alerts watch sends nothing for it. `values` and `trade`
count only the seasons to come in a dynasty league, as they do after its last week, with a
player's points a game from his games before this week, and nothing in any other league. After
its last week a league says when its season ended, as before, whatever Sleeper lists it as.
Every league of a season that is over is listed as complete, so [the reviews](#review) cannot
tell from that in which week such a league ended, and read it from its matchups instead.

Sleeper's documentation lists three season types, pre, regular and post. The commands read any
other type through the schedule, so any other word Sleeper uses between seasons gets the same
answer. They do take it that Sleeper says regular, with a week from 1 to 18, only from the
regular season's week 1 until it leaves week 18, pre only while the next season, its own or its
leagues', has its schedule out and has yet to begin, and post only while the season it gives is
the one just played. The player-list watch takes the word between seasons to be "off". Neither
that word nor how its week counts in the preseason is documented or has been seen yet.

## Documentation

The [SportsTools wiki](https://github.com/JustinGOrefice/SportsTools/wiki) has focused guides
for [getting started](https://github.com/JustinGOrefice/SportsTools/wiki/Getting-Started),
[using the command line](https://github.com/JustinGOrefice/SportsTools/wiki/Using-the-CLI),
[the web app](https://github.com/JustinGOrefice/SportsTools/wiki/Web-App),
[hosting](https://github.com/JustinGOrefice/SportsTools/wiki/Hosting),
[data and privacy](https://github.com/JustinGOrefice/SportsTools/wiki/Data-and-Privacy), and
[development](https://github.com/JustinGOrefice/SportsTools/wiki/Development). Wiki pages are
maintained in [`wiki/`](wiki) and published by GitHub Actions when they merge to `main`; edit
the source files in this repository so documentation stays reviewable with the code. The
first publish requires initializing the GitHub wiki and manually running the publish workflow
with `overwrite` selected.

## Sleeper

The tool reads Sleeper through its [documented API](https://docs.sleeper.com/), which is
read-only and needs no login, so it can never change a lineup or submit a claim. It calls
only documented endpoints and stays far below Sleeper's limit of 1,000 calls a minute.

Responses are cached in your user cache directory, outside the repository: rosters, traded
picks, matchups and playoff brackets for five minutes, transactions for fifteen, leagues and
drafts for up to an hour, and the player list for a day, as Sleeper asks. `draft` reads
the drafts it follows afresh each time it runs, and `--watch` and the web app's Draft page
every 30 seconds. `--refresh`
fetches everything again except the player list. If the player list is due to be fetched
again and Sleeper cannot give it, a copy up to a week old is used instead, and `start-sit`
says so. `sportstools refresh` fetches the player list again once the last fetch is a day
old. `refresh --watch` does so each day at a set time, while the other commands leave the
fetch to it, as
[The player list, before the 1 PM games](#the-player-list-before-the-1-pm-games) describes.
Set `SPORTSTOOLS_CACHE_DIR` to keep the cache somewhere else. The old `SPORTS_TOOLS_*`
setting names are still accepted during the rename. If only the old `sports-tools` cache or
data directory exists, it is reused; new directories are used once they are created.

## Guillotine leagues

A guillotine league cuts the team with the lowest score each week until one team is left,
and Sleeper empties the cut team's roster. Sleeper marks such a league with type 3 in its
settings and gives the last week it cut a team in as `last_chopped_leg`, both fields of the
documented league call that its documentation does not describe. The owner chose on
2026-12-25 (#290) to model such a league, and to tell one by type 3 and the weeks cut so far
by `last_chopped_leg`. How each part is built is Claude's choice, as the owner left it. The
tool counts the weeks the league has left, lifts the bid cap in its last week, says when
your team has been cut, gives the chance to survive this week's cut in place of the
chance to win a matchup, and gives the chance to be the last team left in place of the
chance to win the title. It counts each later week of a pickup, a player or a trade at the
chance the team is still in the league then. A best-ball guillotine league gets the same
chances, from each team's best lineup of the week.

- **The weeks left.** Sleeper's documentation does not say how many teams such a league
  cuts each week, or from which week, so one team is taken to be cut each week. While the
  league is in play, from the end of its draft until Sleeper lists it as complete, a team is
  in it while it has a player on any of its lists, the reserve and taxi lists included,
  since Sleeper empties a cut team's roster. The teams that still have players say how many
  have been cut, and `last_chopped_leg` says when the last cut was made, which covers the
  days after a cut before Sleeper's week moves on. The next cut is in the later of the week
  after the last cut and the league's first week plus the teams cut so far. Before any team
  has been cut, a week whose games are over with every team still in is taken to have had no
  cut, as in a league whose first cut comes after its first week, so the next cut is no
  earlier than the latest week up to the one looked at whose week before is over; that is
  Claude's choice. The league's last week is the one its last two teams play in: the week of
  the next cut plus the teams left, less two. In a league of 16 that starts in week 1 that is
  week 15, and in one of 12, week 11. After a week with two cuts the count runs a week long.
- **Week 17 is the latest.** No week after week 17 counts in a league without playoffs, so
  where at one cut a week the last two teams would play after week 17, as in a league of
  more than 18 teams from week 1, the season ends with week 17, and the lineup commands say
  so after it: "This league's season is over: at one cut a week its last two teams would
  play after week 17, and no week after week 17 counts in a league without playoffs."
- **After its last week** `start-sit`, `alerts`, `matchups`, the digest and the web app's
  pages say "This league's season is over: it cuts a team each week, and its last two teams
  played in week 15.", from the moment that week's cut leaves one team, before Sleeper's
  week moves on. `waivers`, `values` and `trade` answer as they do after any league's last
  week.
- **Your team, once it is cut**, gets no calls and no figures, only "Your team has been cut:
  this league cuts the lowest score each week, and Sleeper shows your team without
  players.", in `start-sit`, `alerts`, `matchups`, `waivers`, `values` and `trade`, on the
  HTML pages and in the web app, and a trade page in the web app is refused with the same
  words. `playoffs` says so too, above the chances of the teams left. The digest's line for
  the league says so, and a digest with no other lineup that decides anything is not sent.
- **Waivers, values and trades** count the weeks from this one to the league's last, as
  for any league, so a pickup's or a player's week after it counts for nothing. In the
  week the last two teams play, a bid can be all you have left, as in a league's last week
  of playoffs, and the bid says why: "This league cuts a team each week, and its last two
  teams play in week 15. No week of its season is left after that one, and the waiver
  budget is taken to start again each season, so the bid is not held to half of what you
  have left." `values` sets the replacement level for a lineup for each team left, and
  says so: "with the 3 teams left".
- **Each later week at the chance to still be in.** The week of the next cut counts in
  full, since every team left plays it, and each week after it at the team's chance to
  still be in the league then, from the same runs that give the chance to be the last team
  left in `playoffs`. A week's points count times that chance, and their variance times its
  square, so a pickup who adds 2.0 points in a week your team is 40% to be in counts 0.8
  there. `waivers` and `values` count your team's chances, for other teams' players and
  free agents too, so a value is what a player is worth to you, and a trade counts each
  team's own. The lineup points a bid is set against count the same way, so a chance shared
  by every week leaves the bid as it is. Each week's reason gives what it counts for, where
  that reads differently to a tenth of a point: "Week 16: starts at RB for a projected 5.4
  points, and Rush Carrier leaves your lineup (+0.4). At the 7% chance your team is still in
  then, it counts +0.0." A line on cover for injuries adds "Each week counts at the chance
  your team is still in then." The targets end with how the weeks count: "This league cuts the
  lowest score each week, so each week after week 15 counts at the chance your team is still
  in then: 81% in week 16 and 63% in week 17.", with a range from the first week to the last
  past three weeks. `values` adds "Every player counts at your team's chance, so a value is
  what he is worth to you.", and a trade gives both teams' chances: "Each week after week 15
  counts at each team's chance to still be in then: yours from 82% in week 16 to 61% in week
  17, Rival Manager's from 70% to 40%. A trade's own effect on either team's chance to
  survive is not counted." Nor is a pickup's. Every week counts in full in the week the last
  two teams play, and while Sleeper has yet to make a cut whose week is over. A week the
  count runs past the week the last two play, as after a week with two cuts, counts nothing.
  On an 18-team league in week 1, `waivers` takes about 4.3 seconds against 3.2 without the
  chances. All of this is Claude's choice.
- **Matchups and playoffs.** Sleeper may still pair the teams each week, but what counts is
  not having the week's lowest score. `matchups` gives the chance to survive this week's
  cut in place of the chance to win a game against one team, with the chance of each team
  left to have the lowest score, as [Matchups](#matchups) describes. `exposure` lists only
  your starters there, each weighed by how far that chance moves with his score, and the
  digest gives the chance in `matchups`' words. `playoffs` gives the chance to be the last
  team left in place of the chance to win the title, with each team's chance to survive the
  next cut, as [The last team left](#the-last-team-left-in-a-guillotine-league) describes,
  and the digest gives the first in `playoffs`' words. `lineup` and the web app show no
  record for such a league, since wins and losses count for nothing there.
- **Best ball.** In a best-ball guillotine league nobody sets a lineup: Sleeper starts each
  team's highest-scoring lineup once the week is over. `matchups` gives the chance to survive
  this week's cut with every team left scoring its best lineup of the week, from 5,000 draws
  of every team's players from a fixed seed, with no changes or swaps to make. `playoffs`
  counts the next cut's week the same way, so its chance to survive the next cut is the one
  `matchups` gives, and counts the weeks after it with the lineup the start/sit engine would
  set, as in any guillotine league. It says so where the chance to be the last team left
  turns on those weeks: "Later weeks count each team with the lineup the start/sit engine
  would set, not its best lineup of the week, which undercounts every team, and most of all a
  team with a deep bench." The waiver targets, values and trades count their later weeks at
  those chances, and add the same line where a week they count turns on a cut after the next
  one: the week right after the next cut's counts at the chance to survive that cut alone.
  The digest gives both chances after the line that Sleeper sets the lineup itself, and, as
  for any best-ball league, is not sent when no other lineup of yours decides anything. In a
  made-up league of 18 teams in week 1, with 16 players a team, `matchups` takes about 1.1
  seconds and `playoffs` about 3.1, against 0.2 and 2.7 without best ball. All of this is
  Claude's choice.
- **Before its draft and once it is over.** Sleeper's matchups were seen to show the
  players of cut teams again once such a league was over, so the teams with players are not
  counted once Sleeper lists it as complete, nor before the draft, when no team has any.
  There, and in [the reviews](#review), the last week comes from the settings alone: the
  league's first week plus its teams, less two, or the week of the last cut where that is
  later. The reviews also read in which week it ended from its matchups, as they do for any
  league Sleeper lists as complete. `playoffs` gives no chance there, and says "This league
  cuts the lowest score each week, so it has no playoffs. Its last two teams play in week
  15.", or played once the season is over. While your team has no players yet, as before the
  draft, it says "This team has no players." in place of that, as in any league.

## Projections

`sportstools projections` lists your players in each league, highest projection first,
with the opponent, the projected points and how far such projections usually miss. With
made-up players:

```
Synthetic League (2026), week 15: Synthetic Squad
  Now         Player                                      Opp   Points   +/-  Games
  QB          Quinn Backer (QB, KC)                       DAL     18.2   6.4     14
  BN          Flex Option (WR, GB) [Questionable]         @DET     9.7   5.1     14
  IR          Hurt Runner (RB, SEA) [IR]                  bye
```

- **Points** are what the player is expected to score under that league's own scoring
  rules, if he plays. The projection comes from the
  [usage model](#the-usage-model-and-the-baseline) built here from past results: his share
  of his team's chances and snaps, what he does with each chance, the opposing defence and
  the points the betting lines expect from his team. When a teammate is ruled out, part of
  his chances is handed to the players left. A player listed questionable for the next
  game is cut by 11%, which is how far below their projections such players have scored
  when they played.
- **+/-** is one standard deviation: how far past projections of that size, for that
  position, missed under the same scoring, made 1% narrower. The miss is measured by
  projecting each earlier week from only what was known before it, and the 1% is the
  setting that the [backtest](#backtest) fitted best for the usage model.
- **Games** is how many past games the projection rests on.

These figures are estimates. The [backtest](#backtest) checks them against past seasons,
counting only players who went on to play and using each game's betting line as it stood
near kickoff, so it says nothing about injuries or late scratches.
Quarterbacks, running backs, receivers, tight ends, kickers,
[team defences](#team-defences) and [individual defenders](#individual-defenders) are
projected.

### The usage model and the baseline

The usage model is the default. The baseline it replaced is still there:
`projections`, `start-sit`, `waivers`, `matchups`, `playoffs`, `exposure`, `review` and
`backtest` take `--source baseline`, and `SPORTSTOOLS_PROJECTIONS=baseline` in `.env` sets
it for every command and for the web app's service. The baseline is the average of a
player's games this season and last, weighted towards the latest, pulled a little towards
the average for his position, and adjusted by up to 10% for the points the betting lines
expect from his team. A kicker is pulled much harder, by the weight of 12 games of the average
kicker where a player on offence has one, since kickers differ from each other less than their
recent games do ([Backtest](#backtest)). It knows nothing of snap counts or the opposing
defence, so it is slow to notice a change in a player's role.

```bash
uv run sportstools start-sit --source baseline
```

- **Usage.** The model takes a player's share of his team's pass attempts, carries and
  targets, weighted heavily towards his latest games, and his share of the offence's
  snaps, which shows a change of role before the statistics do. The share is multiplied
  by the attempts, carries and targets his team is expected to have.
- **Efficiency.** Completions, yards and touchdowns for each chance come from his games
  this season and last, pulled towards the average for his position. Touchdowns are
  pulled hardest.
- **Matchup and team totals.** Yards are scaled by what the opposing defence has allowed
  for each chance, and yards and touchdowns by the points the betting lines expect from
  his team. Neither moves a statistic by more than 20%.
- **Absent teammates.** When a player is not expected to play, 40% of the chances he was
  expected to have goes to the teammates left at his position, in proportion to the
  chances each already expects, or to the whole team when nobody at his position has any.
  40% is the share that fitted past seasons best (ROADMAP.md, Phase 7). Less is handed
  on for each game in a row he has already missed, because his teammates' usage already
  shows those games. This week, the player's Sleeper injury status decides: out or
  doubtful for the next week to be played, injured reserve, suspended and the like for
  any week. The start/sit and waiver reasons say when a projection counts at least a point
  from an absent teammate, and when a start/sit call rests on it.
- **Blend.** The result is four parts model to one part baseline. Kickers, and the
  statistics the model leaves alone, such as fumbles, keep the baseline's figures.
- **What it leaves out.** A questionable player's teammates get nothing from him. It does
  not use player prop lines. The free odds plan returns the current ones, one game at a
  time, but checking them against past seasons needs past prop lines, which are on paid
  plans only and start in May 2023.

Its settings were fitted on the 2013 to 2019 seasons and on no later one. On the 2020 to
2026 seasons it missed by less than the baseline and its lineups scored more, which is why
it is the default (ROADMAP.md, Phase 7). `sportstools backtest --compare` scores it beside
the baseline on the same players and weeks: see [Backtest](#backtest). Each source's +/-
figures are measured from its own past misses and widened by its own spread setting: 0.99
for the model, or 1.03 for a player whose catch scores a full point in your league, and
1.06 for the baseline. The backtest says whether a setting still fits.

The player and team statistics and the schedules come from [nflverse](https://github.com/nflverse), which
publishes them under [CC BY 4.0](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md),
and are read with [nflreadpy](https://pypi.org/project/nflreadpy/). The table that links
nflverse players to Sleeper's comes from
[DynastyProcess](https://github.com/dynastyprocess/data). The usage model also reads
nflverse's snap counts, which start in 2013, and nflverse's table of players to match
them, and nflverse's injury reports, which start in 2009. A past week counts the players
its report listed as out or doubtful before kickoff. The values and the waiver targets read
nflverse's weekly rosters for this season, to know which week each player on injured reserve
went on it. Before a season the draft board reads nflverse's season totals for the three before
it, and each player's NFL draft pick from DynastyProcess's table. If a season's snap counts, injury reports, weekly rosters or team statistics cannot
be loaded, the commands carry on without them. Without team statistics no team defence is
projected, and the reviews do not grade one. nflverse publishes a game's snap counts some
hours after its statistics, and without them only the individual defenders with statistics
have that game. The downloads are kept for up to a day in your
user cache directory, outside the repository, and what is built from them for six hours, so
the first run after that is slower than the rest.

nflverse publishes a season's statistics once games are played, so there are none before
its first game, nor for some hours after it. Until its schedule shows a game of week 2 or
later played, a file of statistics that is not there yet is no error: the commands and the
web app work from last season's games, which count at half weight, and a player who had
none, such as a rookie, has no projection. Each report and page that rests on the
projections has a note that says so, until the season has statistics. What a player has
already scored in week 1 comes from Sleeper, as in any other week. The reviews say that
there is nothing to review yet. Once the schedule shows the season's first game played, each
command asks nflverse for the statistics again, and the web app does when a page is opened,
at most every five minutes. The schedule is one of the downloads kept, so it can be a day or
so behind. Once it shows a game of a later week played, statistics still missing are an
error, as they are at any time when nflverse cannot be reached or a past season's are
missing.

### Team defences

A team defence is projected by a model of its own, whichever source projects the players
(`src/sportstools/projections/defence.py`). Its past games are built from nflverse's team
statistics and the final scores, this season and last, and it projects each statistic
Sleeper scores a defence on, so your league's own scoring applies:

- **Points allowed** follow the betting line. The chance of each of Sleeper's ranges (0, 1
  to 6, 7 to 13 and so on to 35 or more) is the share of past games in which an offence the
  line expected to score about as many points left the defence in that range, the nearest
  counting most. On the seasons fitted, the defence's own record added nothing to the line.
  Without a line the offence is expected to score the league's average, moved by what the
  defence has allowed and what the offence has scored, both pulled towards the average.
  Like Sleeper's, the points allowed leave out what the other team's defence scored, on
  returns, safeties and two-point returns, but not its kick and punt returns.
- **Yards allowed** follow the line the same way, moved by how many more yards than the
  league's average the defence has allowed and the offence has gained, both pulled hard
  towards the average. They are the offence's passing and rushing yards less what it lost
  to sacks, which was not checked against Sleeper's own figure.
- **Everything else** is the league's average for a game times the defence's own rate and
  the offence's rate of giving it up, each pulled towards the league's: sacks and their
  yards, interceptions, fumbles forced and recovered, return touchdowns and yards, safeties,
  two-point returns, blocked kicks, kick and punt return yards, special-teams touchdowns,
  fumbles and recoveries, tackles (solo, assisted and the two together), tackles for a loss,
  quarterback hits, passes defended and punts forced. As the NFL counts them, a tackle made
  with a teammate's help is solo for the one who made it and assisted for the teammate. The
  rarer ones lean towards a defence that faces an offence expected to score little. A fumble
  counts as the defence's when the offence lost it on a play from scrimmage, and as its
  special teams' when it came on a kick or a punt.
- **Not projected**: three-and-outs and fourth-down stops, which nflverse's team statistics
  do not count, and return touchdowns of 50 yards or more and special-teams tackles, which
  they do not split out. Kick and punt return touchdowns count together as special-teams
  touchdowns, and tackles on kicks and punts count with the defence's other tackles. A
  league that pays for any of these on its own gets nothing for it here.

Rebuilt this way, a defence's stat line gave the points Sleeper scored it exactly in 1,319
of 1,368 games from four past seasons of real leagues (96.4%). Its settings were fitted on
the 2013 to 2019 seasons. Over 2020 to 2026, under Sleeper's default scoring for a defence,
its typical miss was 5.79 points, against 6.04 for the league's average and 6.12 for the
defence's own recent average, and its +/- figures fitted best at 0.99 times their size
(0.96 to 1.02), so they are used as measured (`DEFENCE_SPREAD_SCALE`, 1). A defence's score
falls as the offence it faces scores more: in the chance to win a matchup it is linked to
the quarterback it faces at -0.38, to that team's kicker at -0.31, to the other defence at
-0.21 and to its own kicker at +0.19, and to the other players in its game by less
(`DEFENCE_LINKS`). `scripts/defence_check.py` reruns the check, and ROADMAP.md has the rest.

A team defence has no age, so in a dynasty league its value counts this season only.

### Individual defenders

Defensive linemen (DL), linebackers (LB) and defensive backs (DB) are projected by a model of
their own, whichever source projects the players (`src/sportstools/projections/defenders.py`),
so a league that starts them gets start/sit calls, waiver targets, values and the rest for
them too, under its own scoring. Sleeper's more exact positions are read as the three: DE, DT
and NT as DL, ILB, MLB and OLB as LB, and CB, S, SS and FS as DB. A defender Sleeper lets fill
two, such as an edge rusher listed under DL and LB, keeps the one his own position falls under,
as the tool gives every player one position.

- **His games** come from nflverse's player statistics, this season and last: tackles (solo,
  assisted and the two together), tackles for a loss, sacks and their yards, quarterback hits,
  interceptions and their return yards, passes defended and the bonus for three or more in a
  game, fumbles forced and recovered and their return yards, return touchdowns, safeties and
  blocked kicks, in Sleeper's `idp_` names. nflverse has a row only for a game in which he did
  something, so its snap counts give him the games he was on the field for on defence and
  did nothing that scores, once they are out. His tackles include those on kicks and punts,
  as nflverse counts them. As the NFL counts them, a tackle made with a teammate's help is
  solo for the one who made it and assisted for the teammate.
- **His projection** is the average of those games, the latest counting most and last
  season's half as much, pulled towards his position's average by a game or two of it. It
  does not look at the opponent or the betting line: on the seasons fitted, neither a lean
  towards an opponent whose defenders at the position did more or less, nor a rate for each
  snap times his latest share of them, did better by more than a hundredth of a point.
- **Not projected**: bonuses whose stat names Sleeper's documentation does not give, such as
  for 10 or more tackles, 2 or more sacks or a return touchdown of 50 yards or more. Tackles
  on kicks and punts count with his other tackles, since nflverse counts them together;
  Sleeper's scoring has a stat of its own for them, `st_tkl_solo`, which is not projected.
  None of the owner's leagues starts defenders, so his points were not checked against the
  ones Sleeper scored, as a team defence's were.

Its settings were fitted on the 2013 to 2019 seasons, with a common scoring for defenders
(`DEFENDER_WEIGHTS`: a point a solo tackle, a tackle for a loss, a quarterback hit and a pass
defended, half a point an assisted tackle, 2 a fumble recovered, 3 a sack, an interception
and a fumble forced, and 6 a touchdown). Over 2020 to 2026 its typical miss was 3.29 points,
against 3.75 for the position's average and 3.34 for the defender's own recent average, and
its +/- figures fitted best at 0.99 times their size (0.99 to 1.00), so they are used as
measured (`DEFENDER_SPREAD_SCALE`, 1). A defender's score rises and falls with his team's
defence: in the chance to win a matchup he is linked to it at +0.21 for a lineman, +0.17 for
a linebacker and +0.16 for a defensive back, and to the defence his team faces at -0.05,
-0.03 and -0.06 (`DEFENCE_LINKS`). With the other players in his game, defenders included,
the links were within 0.05 of none, so they are left at 0. `scripts/defender_check.py`
reruns the check, and ROADMAP.md has the rest.

In a dynasty league a defender's value follows an age curve for his position, as the other
players' do, and as cover he misses a game as often as they do
([Waivers](#waivers)).

## Start/sit

`sportstools start-sit` picks the lineup with the most expected points in each league,
filling every starting slot, flex and superflex included. It lists the changes from your
current lineup first, then each call, under a line on how old its injury statuses are.
With made-up players, and some rows left out:

```
Injury statuses are current: Sleeper's player list was fetched Fri Dec 18, 5:00 AM EST, 2 h 0 min ago. Sleeper asks for it at most once a day.

Synthetic League (2026), week 15: Synthetic Squad
  Projected points: 55.3 now, 65.5 with these changes (+10.2).
  Changes from your current lineup
    Start Tad Ender (TE, DET) at FLEX, which is empty now (+10.2)
  Recommended lineup
    Slot        Start                                       Opp   Points   +/-  Confidence
    QB          Quinn Backer (QB, KC)                       DAL     18.2   6.4  85%
                  - Projected for 18.2 points, 8.5 more than Flex Option, who would come into the lineup in his place.
    FLEX        Tad Ender (TE, DET)                         GB      10.2   5.0  53% coin flip  NEW
                  - Fills a slot that is empty now.
                  - Projected for 10.2 points, 0.5 more than Flex Option, who would come into the lineup in his place.
                  - That gap is small next to how far these projections usually miss (about 5.0 and 5.1 points), so this is close to a coin flip.
  Bench
    BN          Flex Option (WR, GB) [Questionable]         @DET     9.7   5.1  47% to outscore Tad Ender, a coin flip
                  - Projected for 9.7 points, 0.5 fewer than Tad Ender at FLEX.
                  - That gap is small next to how far these projections usually miss (about 5.1 and 5.0 points), so this is close to a coin flip.
                  - About 1 in 3 players listed questionable sit, and those who play score about 11% below their projection, so Flex Option's is cut by 1.2 points.
```

`start-sit --html reports/week15.html` also writes the report as one HTML page, with each
team's waiver targets under its lineup. The page
loads nothing from the internet, so you can send the file to your phone and open it there.
It holds your real league data: `reports/` is ignored by git, and the page should not be
committed or posted anywhere.

- **Confidence** is the probability that the starter outscores the best alternative, which
  is the player who would come into the lineup if the starter sat. It treats the two
  scores as independent, each spread around its projection by the +/- figure. Two players
  in the same game can be linked by a named setting, which is zero because the
  [backtest](#backtest) found no link between them; the two team defences of one game are
  linked at -0.21 ([Team defences](#team-defences)), and a defender to his own team's defence
  at about +0.2 ([Individual defenders](#individual-defenders)). A call within 5 percentage
  points of 50% is a coin flip, and the report says so. The +/-
  figures hold the usage model's spread setting, 0.99, which the [backtest](#backtest) of
  the 2013 to 2026 seasons fitted best on 2026-12-17, or 1.03 for a player whose catch
  scores a full point in your league. The confidence figures are
  estimates. The backtest checks them against past
  seasons on made-up leagues, counting only players who went on to play and using each
  game's betting line as it stood near kickoff. It does not check them on your own
  rosters, and it does not check the waiver percentages or bids at all.
- A change is a player coming into your lineup or going out of it. A player who starts
  now and still starts is never listed as a change or marked `NEW`, whichever slot he is
  in, and the lineup keeps your starters in the slots they are in wherever it can. When
  the player coming in only fits a slot another starter holds, that starter has to move.
  The move is listed under the change it makes room for, as
  `To make room, move Third Back from FLEX to RB. He starts either way.`
- A starter is never swapped for a bench player projected for the same points.
- A change that is close to even is still listed, and marked, as in
  `Start Spare Passer (QB, KC) at QB in place of First Passer (QB, DAL) (+0.2, a coin flip)`.
  The player coming in is projected a little higher, and is about as likely to score
  fewer points as more, so keeping your starter is a fair choice.
- Under each call are the main reasons for it: the gap to the alternative, who a new
  starter replaces and why, and anything to check, such as an injury status or a
  projection that rests on only a few games.
- A player whose game has kicked off is locked where he is. A player on a bye, or listed
  as out, doubtful, on injured reserve or suspended, is not started. A questionable
  player stays in the running, with a warning and the player to start if he sits, but his
  projection for the next game is cut by 11%: players listed questionable before kickoff
  scored that much below their projections when they played, in 2013-2019 and in
  2020-2026 alike, though that run may have left out the Rams' players to 2015, the
  Chargers' to 2016 and the Raiders' to 2019 (ROADMAP.md, Phase 7). About 1 in 3 of them
  sat. The sit chance is not taken off, because you can still start someone else once he
  is ruled inactive; on the 2020 to 2026 seasons the 11% cut gave better calls whether or
  not you check, and taking the sit chance off as well only helped when nobody checks. The
  reasons say how much was cut.
- A starter with no projection, such as a player with no past games, is left where you have him.
  Players on your reserve and taxi lists are not considered.
- A team whose lineup decides nothing this week gets no calls, only the reason, in the
  same words as the [lineup alerts](#lineup-alerts): Sleeper lists no game for it in a week
  of the league's playoffs, because it has a bye or is out, or the league's last playoff
  week is over, so its season is, or Sleeper lists the league as complete. A later playoff
  round Sleeper has not paired yet, such as next week's, still gets calls. A team cut from
  a [guillotine league](#guillotine-leagues) is told so.
- The report, its HTML page and the web app's league page say when Sleeper's player list,
  which holds the injury statuses, was fetched. Past 24 hours the statuses are marked out of
  date, with a warning at the top and under each team: each confidence then assumes that
  every player shown as able to play does play. A player listed as out is still not
  started, but the call says his status is out of date, so check it before kickoff. The
  same warning shows when the list's age is not known, or when an older copy is used
  because Sleeper could not give it. Set `SPORTSTOOLS_STATUS_MAX_AGE_HOURS` in `.env` to
  change the 24-hour limit. When the projections were built from nflverse's data more
  than an hour before, the report says when too. Rosters and lineups are read again
  within minutes, so their age is not shown.

The tool only recommends. Sleeper's API is read-only, so you make the changes in Sleeper.

## Lineup alerts

`sportstools alerts` checks the lineup you have set in each league for anything a change
before kickoff can still fix. It uses no projections, so it is quick to run on the morning
of the games, and it covers every starter, team defences and kickers included. With
made-up players:

```
Lineup alerts for week 15 of 2026: 3 to look at

Synthetic League (2026): Synthetic Squad
  RB          Hurt Runner is listed Out. His game kicks off Sun Dec 20, 1:00 PM EST.
              You could start: Spare Back (RB, KC).
  WR          Flex Option is listed Questionable: check that he is active before kickoff. His game kicks off Sun Dec 20, 1:00 PM EST.
              If he sits, you could start: Wade Receiver (WR, MIA).
  FLEX        Nobody starts here.
              You could start: Spare Back (RB, KC), Tad Ender (TE, DET).
```

- It flags an empty starting slot, a starter on a bye or without an NFL team, a starter
  listed as out, doubtful, on injured reserve or suspended, and a starter listed as
  questionable. The first four score nothing as they stand. A questionable starter is
  only a warning.
- Under each alert are the bench players who could take the slot: those whose position
  fits it, whose game is still to come and who are not ruled out. It does not rank them.
  `start-sit` says which one to start, because that takes the projections.
- A starter whose game has kicked off is locked, so he is not checked. Once every game of
  the week has kicked off there is nothing left to fix, and the report says so.
- A best-ball league is skipped, because Sleeper sets its lineup. So is a team Sleeper
  lists no game for in a week of the league's playoffs, because it has a bye or is out,
  while it pairs other teams that week. A round it has not paired yet is still checked.
  After the league's last week, that of its playoffs or week 17 where its settings don't
  say when they end, the report says the season is over and checks nothing, and so it does
  from when Sleeper lists the league as complete, in the words `waivers` uses. `start-sit`,
  `matchups`, the Lineup and Matchup tabs and the Leagues page skip such a team in the same
  words. In a [guillotine league](#guillotine-leagues) the last week is the one its last two
  teams play, and a team Sleeper has cut is told so in place of being told it has no
  players.
- `--league` checks one league, and `--week` another week, such as next week for its byes.
- The injury statuses come from Sleeper's player list. Sleeper asks that the list is
  fetched at most once a day, so a status is usually up to a day old, and `--refresh` does
  not fetch it again. The report says when the list was fetched. `refresh --watch` fetches
  it at a set time each day, as [below](#the-player-list-before-the-1-pm-games). Check the
  latest news before kickoff.
- Players on your reserve and taxi lists are not named as options, because starting one
  takes a roster move first.
- The web app has the same alerts, in the same words, on its Alerts page, and the Leagues
  page counts them for each league.

### On your phone, before each round of kickoffs

`sportstools alerts --watch` keeps running and sends the alerts to your phone as a
notification from the web app. It follows the week Sleeper says it is and the NFL's
schedule from nflverse, and 60 minutes before the first kickoff of each round, such as the
1 PM games, the late games or a night game, it checks the lineups as they are set then.
`--lead 90` checks 90 minutes before instead. A game that kicks off within that time of a
round's first joins that round. With made-up players:

```
Watching the lineups. Each round of kickoffs is checked 60 minutes before it, and what needs fixing is sent to each device with notifications turned on. Stop with Ctrl+C.
Next check at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.
Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the alerts with no game make a notification of their own, of use until the week's last kickoff at Mon Dec 21, 8:15 PM EST.
1 lineup alert for week 15
Synthetic League, FLEX: Nobody starts here.
Sent to 1 device.
2 lineup alerts before Sun 1:00 PM EST
Synthetic League, RB: Hurt Runner is listed Out.
Synthetic League, WR: Flex Option is listed Questionable.
Sent to 1 device.
```

- Before each round it sends the alerts on starters whose games are in that round, and
  every other alert it has not sent yet that week, such as an empty slot or a starter on a
  bye. So the first check of a week sends everything there is, saying when a later game
  kicks off, and a starter who is still flagged is sent again before his own game. A round
  with nothing to send sends nothing.
- A tap on the notification opens the Alerts page, with the bench players who could take
  each slot. A notification has room only for the alerts that fit, and says how many more
  the page has.
- It goes at normal urgency, as every notification here does, so a phone saving its
  battery may show it a little late. For an alert on a starter with a game, the check
  before each round, 60 minutes by default or what `--lead` sets, leaves room for a short
  wait, not a long one: the push service holds it only until the round's first kickoff,
  after which it is of no use, and drops it if the phone has not woken for it by then,
  while the watch still prints that it was sent. A phone left still with its screen off
  for hours, in Android's Doze, wakes less and less often, so this can happen.
- An alert with no game, such as an empty slot or a starter on a bye or with no team, is
  sent once a week, at the first check that finds it. The SQLite store in the data
  directory keeps it once it reaches a device, so a watch started again, as a deploy does,
  does not send it again. The push service holds it until the week's last kickoff, so a
  phone that sleeps through the round's kickoff still gets it when it wakes. When the
  round has alerts with a game too, those with no game go first, as their own notification
  titled for the week, as above, and the watch says so. In a round that starts at the
  week's last kickoff, such as Monday night alone, both kinds last as long, so they go
  together as one notification titled for the round. The Alerts page lists every alert
  all along.
- A device that turns notifications on in the middle of a week, after its alerts with no
  game went out, gets those still found at the next check, or at the next try of a round
  while a device is owed a notification, as below, but not at a try between rounds: one
  notification titled for the week, held until the week's last kickoff, and sent to it
  alone. One fixed since is left out, the devices that had them get nothing more, and an
  alert with no game found later goes to every device, as above. The check's line shows that
  notification after the round's own, if any, as "the alerts with no game found earlier this
  week, for 1 device not known to have had them". A device counts as having had them once a
  check's notification of new alerts with no game, or this one, went to it, whether its push
  service took it or not: one that could not is sent it again, as below. So a device gets
  each of the week's alerts with no game once, though one turned on since, at a check that
  finds a new one, gets two notifications titled for the week: the new one, which goes to
  every device, and those found earlier. Turning notifications off and on again gives a
  device a new address at its push service, so it counts as a new device. A device turned on
  after the week's last check and its tries, such as during Monday night's game, gets
  nothing more that week: the Alerts page has them, and from the next week it gets the
  alerts as every device does.
- When a device's push service cannot take a notification, as when it answers with an error
  or cannot be reached, the device is sent it again at the next try, 5 minutes later, or
  sooner when a round's check or another device's wait comes first, to it alone, or with the
  devices that missed the same, as the owner chose on 2026-12-22. The copy has the same tag,
  and the same title but for the count when an alert was fixed since, so on the phone it
  takes the place of the first if that came after all, and is held until the same time. An
  alert fixed since is left out, and a notification whose alerts are all fixed is not sent
  again. A notification of alerts with a game is tried until the round's first kickoff, and
  one with no game, of use all week, the one for a device turned on since among them, every
  5 minutes until the week's last kickoff, between rounds too. Such a try between rounds
  reads the lineups from Sleeper and sends what devices are owed, but none of a round's own
  notifications, which wait for its check, and not the alerts with no game to a device
  turned on since that was never sent them; its line names the next kickoff, as "Checked at
  Mon Dec 21, 9:00 AM EST, before the kickoff at Mon Dec 21, 8:15 PM EST:". A try after a
  round's check and before its first kickoff is a try of that round, and its line names that
  kickoff. The devices that had it get nothing more, and a device that turned notifications
  off is not sent it again, nor anything more at that try. Each try's line says what went to
  how many devices and why some did not, then "Tried again for 1 device in 5 minutes.", or,
  when the next try comes sooner, as a round's check, "Tried again for 1 device at Sun Dec
  20, 12:00 PM EST.", or, with no try left, "Not sent to 1 device before this kickoff.", or
  "Not sent to 1 device before the week's last kickoff." when the line names an earlier
  kickoff. A copy's line begins "again, for 1 device whose push service could not take it:".
  While the devices cannot be read, the line shows each copy as not sent, and while the
  lineups cannot be read, it says "What 1 device is owed is tried again in 5 minutes." when
  the round itself is not tried again then.
- What sending again cannot change is not sent again, as the owner chose on 2026-12-22. A
  push service that answers HTTP 400 (it could not read the request), 401 (it refused the
  request's signature, which this sender always makes), 403 (the key is not the one the
  device turned notifications on with) or 413 (the notification is too long) would answer a
  copy the same, so the device is owed nothing, and the line says why once, then "Not tried
  again for 1 device, since its push service refused it." For 401 and 403 it says to turn
  notifications off and on again on that device if the key was replaced. Such a device
  counts as having had the week's alerts with no game, so it is not caught up, and a new
  notification still goes to it.
- A push service that answers HTTP 429 takes no more for now, and one that answers 503 with
  a `Retry-After` asks the same, as the owner chose on 2026-12-22. So does a 406 with a
  `Retry-After`, as Claude chose: Microsoft's page on its push service's answers, written
  for Windows apps, gives a 406 to a sender past its throttle limit, and says to send again
  after the `Retry-After`. The device is owed it still, but is sent nothing, as below,
  before the time its `Retry-After` asks for, in seconds or as a date, at most a year,
  counted from its answer, or before the next try when a 429 asks for none, and it is tried
  again at the first try after that time. The store keeps the time the push service gave, to
  the second, not that try, as Claude chose on 2026-12-25, so `digest --send`, Send a test
  and the other watch hold the device back no longer than its push service asked: a
  60-second wait asked at noon ends at 12:01 for them, though the watch's own copy waits for
  its try at 12:05. Before, the watches kept the try, which held those back up to 5 minutes
  longer. A 503 or 406 with no `Retry-After` is a failure like any other, tried again at the
  next try, and holds back nothing else from the device. When a push service asks for two
  waits, which can now happen only when two sends go to the device at about the same time,
  such as the lineup alerts and the digest, the one kept last holds, shorter or longer, as
  the latest does by the owner's choice of 2026-12-22, and the store keeps it alone, so both
  watches, and a watch started again, keep to it; a 429 that asks for no time leaves a later
  wait kept as it is, as the owner kept on 2026-12-23. Each watch reads the waits as it
  sends, so a shorter one kept after its own is kept to from its next try: the lineup alerts
  try a device that waits at the try they picked once the wait they knew ends, unless a
  round's check, or a copy to another device, comes sooner, and the digest watch tries its
  copy no sooner than its own push service asked. A wait a watch picked no try for, as one
  the other watch or a test kept, or its own read back after a restart, it keeps to until it
  ends, rounded up to the minute, and tries the device then, the time its line names, as
  Claude chose: a wait to 12:07:30 is "Held back from 1 device until Sun Dec 20, 12:08 PM
  EST, as its push service asked.", so no line names a time before a wait ends. One that
  ends in the last minute before the kickoff the alert is of use until is the exception: it
  is tried as it ends, so the device still gets it, and the line names the minute it ends
  in, as "Held back from 1 device until Sun Dec 20, 12:59 PM EST, as its push service
  asked." for a wait to 12:59:30 before a 1 PM kickoff. The line says "Tried again for 1
  device at Sun Dec 20, 12:15 PM EST, as its push service asked.", even for an alert with no
  game held past the round, which is tried then, between rounds, or, past what it is of use
  for, "Not sent to 1 device, since its push service asked to wait past this kickoff." or
  "Not sent to 1 device, since its push service asked to wait past the week's last kickoff."
  Each says what comes of it once every notification of the try has gone. A later try's line
  that sends it nothing says "What 1 device is owed is tried again at Sun Dec 20, 12:15 PM
  EST, as its push service asked." A round's check that comes first while the wait is on
  sends it nothing and does not put it off; one after the wait has ended sends to it as to
  any device. The other devices' tries go on as before.
- While a push service has asked the watch to wait, the device is sent nothing before that
  time, as the owner chose on 2026-12-23: no new round's notification, no alerts with no
  game found earlier this week, and no copy. The weekly digest keeps to the same waits, as
  below. RFC 8030, the web push standard, has a 429's `Retry-After` say how long the sender
  "is requested to wait before it makes another request" to the device, and lets a push
  service end subscriptions that get too many messages. Before, as the owner chose on
  2026-12-22, only the copies of what the device was owed waited, and a new notification
  still went to it. What it is held back from is owed to it, and goes once the wait ends,
  if that is before the kickoff it is of use until: the round's first, the week's last for
  alerts with no game, or the first for the digest. The line says "Held back from 1 device
  until Sun Dec 20, 12:15 PM EST, as its push service asked.", or, when the wait ends past
  that, "Not sent to 1 device, since its push service asked to wait past this kickoff." A
  wait that ends by the next try, as one a 429 that asks for no time does, is not said to
  be asked for, here or in the lines above: "Held back from 1 device until Sun Dec 20, 12:05
  PM EST.", or "Not sent to 1 device before this kickoff." So a 429 on Sunday at noon that
  asks to wait past the late kickoffs keeps their alerts from that device. The other devices
  get them as before. The store keeps each device's latest wait for every week, not for the
  week alone, so it holds into the next week, and after a restart of either watch.
- `digest --send` and the web app's **Send a test** keep to the same waits, as the owner
  chose on 2026-12-24. During a wait they send that device nothing, and say when the wait
  ends: "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 12:15 PM
  EST." The other devices get it as before. A wait either is asked for, by a 429, or a 503
  or 406 with a `Retry-After`, is kept where the watches keep theirs, so they keep to it
  too: from the push service's answer, for as long as its `Retry-After` asks, or for 5
  minutes, the time between a watch's tries, when a 429 asks for none, rounded up to the
  minute. The line says "Nothing more is sent to 1 device until Sun Dec 20, 12:15 PM EST,
  as its push service asked.", or, for a 429 with no time, "Nothing more is sent to 1
  device until Sun Dec 20, 12:05 PM EST.", and nothing goes to the device before then, from
  these or the watches: a wait that would end at 12:14:30 is kept to 12:15. A send held
  back gives the time a wait ends rounded up to the minute, so a send at that time goes: a
  wait a watch kept to 12:15:01 is given as 12:16. Since the watches keep the time a push
  service's wait ends, not their next try (2026-12-25), a send is held back no longer than
  the push service asked: after a 60-second wait the digest watch got at 5:15 PM, a test at
  5:17 goes, where it was held back until 5:20. As with the watches, a wait kept takes the
  place of the device's last, but for a 429 that asks for no time, which leaves a later one
  as it is. Before, they sent at once and kept no wait they were asked for.
- HTTP 404 and 410 mean the device turned notifications off. Any other answer, as a 5xx or a
  406 with no `Retry-After`, and no answer, as when the push service cannot be reached or
  does not answer in time, is tried again: what another 4xx means is each push service's
  own, and some pass, so one taken as final could lose an alert a later try would get
  through.
- The lineups are read from Sleeper again at each check. The injury statuses are as old as
  Sleeper's player list, which is fetched at most once a day. With `refresh --watch`
  running, as on the server, it is fetched at 11:40 AM each day, so the check before the
  1 PM games reads it 20 minutes old, and every later check that day under 8 hours old.
  Check the latest news all the same.
- When nflverse cannot be reached, the schedule it downloaded last stands in, if it is under
  a week old. When Sleeper cannot be reached, or the devices or the store cannot be read, it
  tries again 5 minutes later, and every 5 minutes after until the round's kickoff, as the
  owner chose on 2026-12-22: any try that reads the lineups and the devices sends the
  round's alerts, as the first would have. Each such try's line says "Tried again in 5
  minutes.", and the last before the kickoff's "Not tried again before this kickoff." What a
  device is owed is tried at the same tries, or later if its push service asked, and after
  the kickoff, for alerts with no game, as above. Of a round's two notifications, the second
  waits for the next try when the first could not be sent, or goes anyway if no try is left,
  and one that went is not sent again. Alerts with no game that no try of the round could
  send are tried again before the next round, and one found at a later check comes as a
  notification of its own, so it does not take the place of one sent before. It takes no
  `--week` or `--season`, and it reads the week again every 30 minutes, so it moves on to
  the next week by itself.
- Once the regular season is over it says so in one line, sends nothing and reads the week
  again every 30 minutes until there is a week 1 of the next season to watch.
- The store keeps what reached a device or is owed to one: each alert, each round once its
  check sent something that did, and, for the week, each device that was sent its alerts
  with no game, each notification a device is owed until it has it, the alerts each
  notification held, by its tag, and, for every week, how long a device's push service last
  asked to be sent nothing, by a digest of the device's address at its push service, never
  the address. So a watch started again, as a deploy does, sends no device an alert with no
  game it was kept as having had, and no round's notification twice, and sends a device what
  it is owed, to it alone, at its next try or check, no sooner than its push service last
  asked, unless what was sent could not be kept. A starter who is still flagged is sent
  again before his own game all the same, as above. What reached no device and is owed to
  none is not kept, as with the digest, so a round that sent nothing, or nothing that
  reached a device, is checked again by a watch started before its kickoff, which sends only
  what no device has got. An alert with no game that reached no device, as when none had
  notifications on, is kept once a device turned on since gets it. A watch started between a
  round's tries checks it at once, and one started while a device is owed something tries at
  once, between rounds too. When what was sent cannot be kept, the line it prints says so,
  and it is kept at the next check that can. The alerts each notification held, and then
  what a device is owed, are kept before the round and the devices, so a store that fails
  between them leaves the watch started again to send a notification twice, not to lose it
  or a line of it. A round's notification sent anew under the same tag, as by a watch
  started again after the store could not keep the round, holds every alert still found that
  the first held, those kept as sent too, as the owner chose on 2026-12-22, so on a phone
  that had the first it takes no line away. The notification for a device that has not had
  the week's alerts with no game does the same. So one sent anew under a tag settles what a
  device was owed under it, and the device gets no older copy after it. While the store
  cannot be read, a round due then is checked and printed but not sent, since what was sent
  before cannot be known, and tried again 5 minutes later, as when the devices cannot be
  read. While the devices cannot be read, the line says so, one turned on since waits for
  the next check, and one owed a notification for the next try.
- Without a key for notifications it only prints what it would send, and leaves the store
  alone, so one that cannot be read holds nothing back.

To turn the notifications on:

1. `uv run sportstools push-key` makes the key the service signs them with (VAPID) and
   writes it to `.env` as `SPORTSTOOLS_PUSH_KEY`. A device that turned them on with one key
   gets nothing signed with another, so it will not replace a key without `--replace`.
   `--print` prints a new key instead of writing it, for a server's `.env`. Set
   `SPORTSTOOLS_PUSH_CONTACT` to a `mailto:` address as well: it goes to the push services
   with each notification, so they can reach you about them, and Apple's may refuse
   notifications without one. Then start the service again.
2. On each device, open the web app's Settings and press **Turn on notifications on this
   device**, then allow them. **Send a test** sends one at once, unless the device's push
   service asked to wait, as above, and **Turn off** stops them on that device. A device
   turned on in the middle of a week gets that week's alerts with no game at the next check,
   as above. The device is kept in the SQLite file described under [Backtest](#backtest), so
   the service needs its data directory.

An Android phone gets them in Chrome, as tried on 2026-12-21. An iPhone or iPad gets them
only from the app added to the home screen, from iOS 16.4: install it as under
[Installing it](#installing-it) and turn them on from there. That has not been tried yet.

Each notification goes through the push service of the device's browser, such as Google's
for Chrome or Apple's for Safari, which delivers it. It is encrypted for that device
alone (RFC 8291), so the push service cannot read the league names and players in it. The
service sends to no other address: a subscription to any other host is refused.

### The player list, before the 1 PM games

Each command fetches Sleeper's player list, with its injury statuses, when it needs it and
the last fetch is a day old, so the time of day it is fetched drifts with whatever needed it
first. The check before Sunday's 1 PM games could then read statuses from the afternoon
before. `sportstools refresh --watch` keeps running and fetches the list each day at 11:40 AM
Eastern time: after the inactives for the 1 PM games are out, 90 minutes before kickoff,
and before the alerts' check at noon. Every command after it reads that copy from the
cache. `--at 11:50` fetches at 11:50 instead. With made-up times:

```
Fetching Sleeper's player list once a day at 11:40 AM EST, never within 24 hours of the last fetch, while Sleeper says there are NFL games. Stop with Ctrl+C.
Sleeper's player list was fetched at Sat Dec 19, 11:40 AM EST. Next fetch at Sun Dec 20, 11:40 AM EST.
Fetched Sleeper's player list at Sun Dec 20, 11:40 AM EST.
Sleeper's player list was fetched at Sun Dec 20, 11:40 AM EST. Next fetch at Mon Dec 21, 11:40 AM EST.
```

- It never fetches the list within 24 hours of the last fetch, its own or another
  command's, as Sleeper asks.
- A fetch later in the day than 11:40, by the watch trying again after a failure or by
  another command while the watch was stopped, is followed by one 24 hours after it, so
  that a day of games almost always has a list under a day old. On a Tuesday or a
  Wednesday, which have no games most weeks, it waits for 11:40 the next day instead: that
  one gap longer than 24 hours moves the fetch back to its time. A game on a Tuesday or a
  Wednesday after such a gap is checked with an older list, which its report says.
- It keeps the time of its next fetch in the cache. Until then the web app and every other
  command read the copy in the cache, even one over a day old, as in that longer gap, rather
  than fetch the list themselves and move its time. Their reports say how old the list is.
  Five minutes after a fetch the watch planned and has not made, as when it is stopped, they
  fetch the list as they did before.
- When Sleeper cannot give the list, it tries again 5 minutes later, three times, the last at
  11:55, before the alerts' check, and then every 30 minutes. While Sleeper says it is the
  offseason (taken to be the season type "off", which its documentation does not list), it
  fetches nothing, and asks again each day at 11:40.
- It keeps the list as Sleeper sent it, checked but not read into players, so it takes
  little memory.
- Whether Sleeper's list shows the inactives by 11:40 has not been checked yet.
- `sportstools refresh` without `--watch` fetches the list once, now, if the last fetch is
  a day old, and otherwise says when it can be. It does so even while the watch waits, and
  the watch then counts its 24 hours from that fetch.

## Weekly digest

`sportstools digest` puts each league's week in one line: how many changes `start-sit`
recommends and the points they gain, the chance to win the matchup with the lineup as set
and with those changes, as `matchups` gives it, or in a
[guillotine league](#guillotine-leagues) the chance to survive the week's cut, the chance to
win the title, as `playoffs` gives it, or in a guillotine league the chance to be the last
team left, and how many lineup alerts the lineup has. The words are those commands' own. With
made-up players:

```
Week 15: 1 change to make, 1 lineup alert
Synthetic League: 1 change to make (+9.9 points). Chance to win: 7% with your lineup as set, >99% with the start/sit changes. Chance to win the title: 7%. You are in the final. 1 lineup alert.
```

- A league without a team of yours is left out, and so is a chance a command leaves out,
  such as for a team with no game this week. Those commands say why.
- A lineup that decides nothing this week gets the reason `alerts` gives in place of its
  changes, and the title leaves its changes out: a team Sleeper lists no game for in the
  league's playoffs, such as one on a bye, a team whose league's season is over, and a team
  in a best-ball league, where Sleeper sets the lineup. When no lineup of yours decides
  anything, as in week 18 once every league's playoffs are over, there is no digest and
  nothing is sent.
- When the injury statuses may be out of date, it starts with the warning `start-sit`
  gives. While nflverse has no statistics of the season, before its first game and until they
  are out, it says before the leagues that the projections rest on last season's games.
- It looks from the week it is now, as `playoffs` does, so it takes no `--week`. `--league`
  and `--source` work as on the other commands.
- `--send` also sends it, once, to each device with notifications turned on, but not to one
  whose push service asked to wait, by a time still to come: the line says when its wait
  ends. A wait `--send` is asked for is kept for the watches, as
  [Lineup alerts](#on-your-phone-before-each-round-of-kickoffs) says. A tap opens the
  Leagues page.

### On your phone, before each week's first game

`sportstools digest --watch` keeps running and sends the digest once a week, 3 hours before
the week's first kickoff, whichever day that is: a Thursday night, or Christmas Day. So every
call of the week can still be acted on. `--lead 120` sends it 120 minutes before instead.
With made-up players:

```
Watching for the weekly digest. Each week's is sent 3 hours before its first kickoff to each device with notifications turned on. Stop with Ctrl+C.
Next digest at Sun Dec 20, 10:00 AM EST, before the week's first kickoff at Sun Dec 20, 1:00 PM EST.
The week 15 digest at Sun Dec 20, 10:00 AM EST, before the first kickoff at Sun Dec 20, 1:00 PM EST:
Week 15: 1 change to make, 1 lineup alert
Synthetic League: 1 change to make (+9.9 points). Chance to win: 7% with your lineup as set, >99% with the start/sit changes. Chance to win the title: 7%. You are in the final. 1 lineup alert.
Sent to 1 device.
The week 15 digest was sent at Sun Dec 20, 10:00 AM EST. The week is read again every 30 minutes.
```

- **The digest rests on the news as it stands when it is sent:** the projections, and the
  injury statuses in Sleeper's player list, which is fetched at most once a day. News that
  comes later, such as a starter ruled out on the Saturday, reaches your phone through the
  lineup alerts before each round of kickoffs, from `alerts --watch`. Run both.
- With [`refresh --watch`](#the-player-list-before-the-1-pm-games) fetching the list at
  11:40 AM each day, a digest sent before a Thursday night game, at 5:15 PM, has that day's
  list. When the week's first game kicks off at 1 PM, the digest goes at 10 AM, before that
  day's fetch, so its statuses are from 11:40 AM the day before, about 22 hours old. The
  lineup alerts' check at noon has the new list. Either way the list is under a day old, so
  the digest reads it from the cache and never fetches it itself.
- It follows the week Sleeper says it is and nflverse's schedule, as `alerts --watch` does,
  and reads the leagues from Sleeper afresh when it builds the digest. Once the regular
  season is over it says so in one line and waits for the next one, as that watch does.
- The SQLite store in the data directory keeps which weeks' digests reached a device, and
  each device a week's digest is owed to, until it has it, so a watch started again, as a
  deploy does, never sends one twice, and sends a device it owes the digest to it alone. It
  keeps the waits push services asked for too, the lineup alerts' and `--send`'s among them,
  as below. A digest sent with `digest --send` is not kept, so the watch still sends its
  own.
- When Sleeper or nflverse or the devices cannot be read, it tries again 5 minutes later,
  and every 5 minutes after until the week's first kickoff: "Tried again in 5 minutes.",
  and on the last try "Not tried again this week." That is the time the digest is for, so
  it is tried until then, as a round of lineup alerts is until its kickoff, not three times
  over ten minutes, as before 2026-12-22.
- Once it went to the devices, each is dealt with as the lineup alerts deal with one, as the
  owner chose on 2026-12-22. A device whose push service could not take it is sent it again,
  to it alone, or with the others owed it, at the next try and each after until it has it or
  the first game kicks off: the same digest, built once, or anew by a watch started again
  since. The devices that had it get nothing more. A device whose push service refused it
  for good (HTTP 400, 401, 403 or 413) is not sent it again, and the line says why once. One
  whose push service answered 429, or 503 or 406 with a `Retry-After`, is sent it no sooner
  than asked, rounded up to a try, and not at all when that is not before the first kickoff.
  The wait is kept as the push service gave it, to the second, so the lineup alerts,
  `digest --send` and Send a test keep to that, and not to the copy's try.
  A device that turned notifications off (HTTP 404 or 410) is taken out of the store. The
  line says what went to how many devices and why some did not, then "Tried again for 1
  device in 5 minutes.", "Tried again for 1 device at Thu Dec 17, 5:30 PM EST, as its push
  service asked.", "Not sent to 1 device before the first kickoff." or "Not sent to 1
  device, since its push service asked to wait past the first kickoff." A copy's line begins
  "The week 15 digest at Thu Dec 17, 5:20 PM EST, before the first kickoff at Thu Dec 17,
  8:15 PM EST, again, for 1 device whose push service could not take it:", and while a copy
  is all there is to send, the line before it says "Next copy of the digest, for 1 device
  whose push service could not take it, at Thu Dec 17, 5:20 PM EST, before the week's first
  kickoff at Thu Dec 17, 8:15 PM EST." A device turned on after the digest went to the
  devices gets nothing that week.
- A device whose push service asked either watch, `digest --send` or a test to wait, by a
  time still to come, is not sent the digest, nor a copy, before then, since the owner chose
  on 2026-12-23 that it be sent nothing until then. So a 429 the lineup alerts got holds
  back the digest too, and one the digest got holds back the lineup alerts. The digest is
  owed to it and sent once the wait ends, rounded up to the minute, the time the line names,
  if that is before the first kickoff: "Held back from 1 device until Thu Dec 17, 5:40 PM
  EST, as its push service asked." One whose wait ends in the last minute before the first
  kickoff is sent it as the wait ends, and the line names the minute it ends in. A wait that
  does not end before the first kickoff holds it back for the week: "Not sent to 1 device,
  since its push service asked to wait past the first kickoff." A wait that ends by the next
  try, as one a 429 that asks for no time does, is not said to be asked for: "Held back from
  1 device until Thu Dec 17, 5:20 PM EST.", or "Not sent to 1 device before the first
  kickoff." When a copy is all there is and every device it is owed to is held back, the
  line says "again, for 1 device whose push service could not take it: nothing is sent now."
  then when it is held back until. A copy to a device whose push service asked the digest to
  wait is tried no sooner than that, though a shorter wait the lineup alerts got was kept
  after it.
- A digest that reached no device and is owed to none, as one every push service refused,
  is not kept, so a watch started again before the first kickoff sends it again. One that a
  device's push service asked to wait past the first kickoff is kept all the same, as one
  that reached no device, so a watch started again sends that device no copy sooner, and
  the line says "Nothing more is sent for week 15.", not that it was sent. A watch started
  after a week's first kickoff leaves that week's digest out.
- When the store cannot keep what was sent, the line says so: "It cannot be kept as sent
  (...), so the watch started again may send it again.", or, once the digest is kept and
  what a device is owed is not, or when what cannot be kept is that it reached no device
  while a push service asked to wait past the first kickoff, "What the devices are owed
  cannot be kept (...), so the watch started again may send a device the digest again, or
  sooner than its push service asked."
- A phone that is off when it is sent gets it when it is back on, until the week's last
  kickoff. It goes at normal urgency, as the lineup alerts do, so a phone saving its battery
  may show it a little later.
- It sends to the devices the lineup alerts go to, with the same key: turn them on as
  [Lineup alerts](#on-your-phone-before-each-round-of-kickoffs) says. Without a key it only
  prints what it would send, and leaves the store alone, as the lineup alerts do, so a
  device owed the digest still gets it from a watch started with the key before the first
  kickoff.

## Matchups

`sportstools matchups` gives the chance to win this week's matchup in each league, with
the lineup you have set and with the changes `start-sit` recommends. With made-up players,
on a Saturday:

```
Synthetic League (2026), week 15: Synthetic Squad against Rival Squad
  Chance to win: 20% with your lineup as set, 35% with the start/sit changes.
  Projected score: 51.3 ± 15.5 as set and 60.7 ± 17.0 with the changes, against 69.6 ± 15.5.
  The start/sit changes
    Start Spare Back (RB, KC) at FLEX in place of Hurt Runner (RB, SEA) [Out] (+9.4)
  A riskier or steadier choice
    No bench player raises the chance to win by 0.5 percentage points or more, so the lineup with the most expected points also gives the best chance.
  Your starters as set
    Slot        Player                                      Opp   Points   +/-
    QB          Quinn Backer (QB, KC)                       DAL     19.6   8.3
    RB          Rush Carrier (RB, DAL)                      @KC     11.2   8.4
    WR          Wade Receiver (WR, MIA)                     BUF     12.4   8.0
    TE          Tad Ender (TE, DET)                         GB       8.1   6.0
    FLEX        Hurt Runner (RB, SEA) [Out]                 NYJ      0.0        ruled out
  Starters for Rival Squad
    Slot        Player                                      Opp   Points   +/-
    QB          Other Passer (QB, BUF)                      @MIA    18.2   8.3
    RB          Rival Back (RB, GB)                         @DET    13.0   8.4
    WR          Rival Wideout (WR, NYJ)                     @SEA    14.1   8.0
    TE          Rival Tight (TE, LAR)                       @SF      6.9   6.0
    FLEX        Early Bird (WR, NE)                         MIN     17.4        scored
```

- Each starter's score is treated as the start/sit calls treat it: spread normally around
  his projection, with the projection's spread as one standard deviation. A team's score
  is the sum of its starters', so the gap between the two scores is normal too, and the
  chance to win is the chance the gap is above zero. Nothing is simulated: under these
  assumptions the figure is exact. Two players in one game, on either team, are linked by
  the same setting as the start/sit calls, which the backtest measured at 0. A team defence
  is linked to the players in its game by its own settings, most of all the quarterback it
  faces, at -0.38 ([Team defences](#team-defences)), and an individual defender to his own
  team's defence at about +0.2 ([Individual defenders](#individual-defenders)).
- Your opponent's lineup counts as it is set now. When it has a slot that will not score as
  it stands, the report says they may still change it.
- A starter whose game is over counts at his points in Sleeper. One whose game is on counts
  at his points so far and the share of his projection for the time left on the clock,
  taking a game to last three and a half hours and to score at an even rate. That is
  rough, so the report names those games and asks you to run it again once they end. A team
  defence's points so far hold what its points allowed so far score, which only falls as
  the game goes on, so its points so far and its projection count by the time gone and the
  time left.
- A starter on a bye, without an NFL team or ruled out counts as 0, as does a starter with
  no projection, such as a player with no past games. The report names each one without a projection,
  on either team. A questionable starter counts as if he plays, at his projection less
  the cut for being listed questionable, as in `start-sit`.
- **A riskier or steadier choice.** The lineup with the most expected points does not
  always give the best chance to win: a team expected to lose needs a score that can swing
  high, and one expected to win a steady one. For each bench player, the report checks
  starting him in place of the starter `start-sit` would take out, and lists each swap
  that raises the chance to win by half a percentage point or more. The spreads depend
  only on a player's position and projection size, so two players seldom differ enough in
  risk to make up for fewer points, and most weeks the report says the recommended lineup
  is also the best chance. Once every starter's game has kicked off, nothing is left to
  choose, and the report says the lineup is locked instead.
- **A playoff round over two weeks.** When the league's playoff rounds, or its final, last
  two weeks and Sleeper pairs the same two teams in both, the chance to win is for the
  round: the team that scores more over both weeks wins it. The other week's gap is added
  to this week's, and so is its spread, with the two weeks independent, as `playoffs` adds
  them. The riskier or steadier choice is weighed over the round too, so a team behind
  after the first week is shown the players who can swing high. In the second week, with
  made-up players:

  ```
    Chance to win the round of weeks 15 and 16: 41% with your lineup as set, >99% with the start/sit changes.
    Final score in week 15: 100.00 against 98.00, so you start week 16 2.00 points ahead.
    Projected score in week 16: 55.3 ± 1.0 as set and 66.2 ± 1.4 with the changes, against 57.6 ± 1.2.
    Round score so far, from week 15: 100.00 against 98.00. Week 16 is still to play.
    Projected round total: 155.3 ± 1.0 as set and 166.2 ± 1.4 with the changes, against 155.6 ± 1.2.
  ```

  The round's score so far adds Sleeper's points for every starter whose game has kicked
  off, in either week, and is left out until one has. The projected round total adds the
  two weeks' projected scores. The other week counts at Sleeper's points once its games are over, as set with the points
  so far while they are on, and, before anyone has set a lineup for it, with the lineup
  `start-sit` would set for each team, with today's injury statuses. When Sleeper pairs
  other teams in the round's other week, the chance is for this week alone, and the report
  says so.

  Once every game of either week has kicked off, the round stays in view: its score so far,
  its projected total and the chance to win it. In place of the riskier or steadier choice
  the report says the lineup is locked, and in the first week that the next week's lineup
  is still to set:

  ```
    A riskier or steadier choice
      Every game this week has kicked off, so the lineup is locked. Week 16's lineup is still to set.
  ```
- **The game against the median.** In the regular season of a league that also plays each
  team against the median score each week, the report gives the chance to finish in the top
  half of the week's scores, which wins that game, with your lineup as set and with the
  start/sit changes. Every other team counts as its lineup is set now, as `playoffs` counts
  it, and the week is played out 20,000 times from a fixed seed, so the same lineups give
  the same chance. In the playoffs that game is left out, and the report says so.
- **A best-ball league.** Sleeper starts each team's highest-scoring lineup once the week is
  over, so the chance to win is for each team's best lineup of the week. Each player who
  can score is counted as a starter is above, his score is drawn around that, independent
  of the others, each team's best lineup is taken from the draws, and the week is played out
  5,000 times from a fixed seed. With made-up players:

  ```
    Chance to win: >99%, with each team scoring its best lineup of the week.
    Projected score: 65.5 ± 1.2 against 57.6 ± 1.1.
    A riskier or steadier choice
      Sleeper sets the lineup itself in a best-ball league, so there is nothing to choose.
  ```

  The projected scores are the best lineups', so a deep bench raises them. The report then
  lists every player on each team who can score in place of the starters. A best-ball
  league's chance is for this week alone, also in a playoff round over two weeks. In the
  regular season of a best-ball league that also plays the median, the report gives the
  chance to finish in the top half of the week's scores from the same runs: every other
  team's players are drawn the same way, from a seed of their own, each team scores its
  best lineup of the draws, and a tie at the line between the halves shares the places
  left above it. Drawing every team's best lineup takes a few seconds in a league of 12.
- **A league that cuts the lowest score each week.** In a
  [guillotine league](#guillotine-leagues) what counts is not having the week's lowest
  score, so the report gives the chance to survive this week's cut in place of the chance to
  win, with your lineup as set and with the start/sit changes, then every team left, the
  likeliest to have the lowest score first. With made-up players:

  ```
  Synthetic League (2026), week 15: Synthetic Squad
    Chance to survive this week's cut: 7% with your lineup as set, >99% with the start/sit changes.
    Projected score: 55.6 ± 0.8 as set and 65.6 ± 0.9 with the changes.
    4 teams are left, and the lowest score this week is cut.
    The start/sit changes
      Start Tad Ender (TE, DET) at FLEX, which is empty now (+9.9)
    A riskier or steadier choice
      No bench player raises the chance to survive the cut by 0.5 percentage points or more, so the lineup with the most expected points also gives the best chance.
    Each team left, with its projected score as set and its chance to have the lowest score this week:
      Team                                          Points   +/-  Lowest
      Synthetic Squad (you)                           55.6   0.8     93%
      Third Manager                                   57.5   0.9      5%
      Rival Manager                                   58.0   0.9      2%
      Fourth Manager                                  75.7   0.9     <1%
  ```

  Your starters as set follow, as above, with no other team's. Each team's score is treated
  as for the chance to win, and as independent of every other team's, since the setting
  that links two players in one game is 0. The chance that a team has the lowest score is
  then one integral over its score, of the chance of each score times the chance that every
  other team scores more, worked out exactly to well within a hundredth of a percentage
  point, so nothing is simulated. Every other team left counts as its lineup is set now,
  with the points so far, and the report counts the teams that start a slot that will not
  score as it stands, or a starter without a projection or in a game on now. A team whose
  every starter's game is over has a fixed score. A tie for the lowest score between fixed
  scores, compared to the hundredth, is split evenly, since Sleeper does not document how it
  breaks one, and a chance reads 0% or 100% only where the fixed scores settle it. The
  riskier or steadier choice is weighed by the chance to survive, and the first swap listed
  says which helps: a score that can swing high, or a steadier one. When Sleeper still pairs
  your team with another, the report names that team and says the game is left out. The
  chance is for the week of the next cut. A later week says the teams left then are not
  known yet while the week before it has games to play, or while the next cut's games are
  over and Sleeper has yet to make it. A week whose cut Sleeper has made, with your team
  still in, says so and names the next, in place of saying that every game has kicked off,
  and a week before the league's first says no team is cut before it.
- **A best-ball league that cuts the lowest score each week.** Every team left scores its
  best lineup of the week, drawn as for a best-ball game above, from one set of 5,000 runs
  of every team's players, and the chance to survive is the share of the runs in which your
  best lineup does not score the least of the teams left, a tie split evenly. It reads 0% or
  100% only where the games already over settle it. With the made-up players above:

  ```
  Synthetic League (2026), week 15: Synthetic Squad
    Chance to survive this week's cut: >99%, with each team scoring its best lineup of the week.
    Projected score: 65.7 ± 0.9.
    4 teams are left, and the lowest score this week is cut.
    A riskier or steadier choice
      Sleeper sets the lineup itself in a best-ball league, so there is nothing to choose.
    Each team left, with the projected score of its best lineup and its chance to have the lowest score this week:
      Team                                          Points   +/-  Lowest
      Third Manager                                   57.5   0.9     67%
      Rival Manager                                   58.0   0.8     33%
      Synthetic Squad (you)                           65.7   0.9     <1%
      Fourth Manager                                  75.7   0.9     <1%
  ```

  Your best lineup fills the flex your lineup as set leaves empty. The report then lists
  every player of yours who can score, and its cautions count the other teams' players
  without a projection or in a game on now. Where the players who fit each two of a team's
  starting slots are apart or one group holds the other, as in any league whose slots'
  positions nest, as those of a position's own slot, FLEX and SUPER_FLEX do, each best
  lineup is found by filling the slots from the fewest players who fit them to the most,
  each with the highest score left that fits it, which gives the same lineup as the
  start/sit engine and is far faster. Otherwise, as for a team with a receiver, a back and a
  tight end in a league with both WRRB_FLEX and REC_FLEX, it is found as the start/sit
  engine finds it. In a made-up league of 18 teams with 16 players each that takes about 1.1
  seconds.
- A team with nobody to start is skipped, as `start-sit` counts
  players, since one on the reserve or taxi list cannot score this week. So is a team
  whose lineup decides nothing this week, in the same words as `start-sit`: Sleeper lists
  no game for it in a week of the league's playoffs, because it has a bye or is out, or
  the league's last week is over, so its season is, or Sleeper lists the league as
  complete. That holds once the week's
  games have kicked off too. Any other week without an opponent says only that Sleeper
  lists none: one outside the playoffs, as in a league without head-to-head games, or a
  playoff round Sleeper has not paired yet, such as next week's. Everything else is
  skipped once the week's last game has kicked off, since Sleeper has the score, except in
  a playoff round over two weeks whose other week Sleeper pairs the same two teams in, as
  above, and except that a best-ball week is left to Sleeper even then. A team cut from a
  [guillotine league](#guillotine-leagues) is told so.
- `--league` looks at one league, `--week` at another week and `--source baseline` uses the
  baseline's projections in place of the usage model's.
- The [backtest](#backtest) checks this chance to win against past seasons, on made-up
  teams before kickoff, with each team's lineup set by the start/sit engine. It does not
  check the median game, best-ball leagues, a two-week round or a game already under way.
  The output is real league data, opponents included, so it stays out of the repository.
- The web app's league page shows the same figures and words on its Matchup tab.

## Playoffs

`sportstools playoffs` gives the chance to win each league's championship, through the
playoff bracket Sleeper keeps for it. With made-up teams, before round 1:

```
Chances in the playoffs, from week 15 of 2026

Synthetic League (2026): Synthetic Squad
  Chance to win the title: 13%. Chance to reach the final: 25%.
  Next: round 1, in week 15, against Made-Up Mavens. Chance to win it: 65%.
  Each team that can still win it, with its chance to reach the final and to win it:
    Team                                      Final  Title
    Rival Squad                                 66%    41%
    Placeholder Pros                            62%    29%
    Synthetic Squad (you)                       25%    13%
    Sample Sluggers                             21%     8%
    Fixture Foes                                17%     6%
    Made-Up Mavens                               9%     3%
```

- Each match goes to the team that scores more over its round, and each team's score in a
  week is figured as `matchups` figures it. The weeks and the rounds are independent, so
  the chance is worked out exactly through the bracket, without a simulation. For one week
  it gives the same chance as `matchups` does for the lineups as set.
- This week's lineups count as they are set, with the points scored so far. In a later
  week every team, yours included, counts with the lineup `start-sit` would set, and with
  today's injury statuses. A week of a round that has been played counts at Sleeper's
  points.
- A round lasts one week or two, by the league's settings. A round over two weeks goes to
  the team that scores more over both, and the report says so.
- The games for third and fifth place are left out: the title game is the last match a
  team reaches by winning. A team with a bye is sure of its next round.
- Under the table comes the bracket, every team's: each match on the way to the title, with
  its result once it is decided, Sleeper's points so far once its round has kicked off, and
  each team's chance to win it. The next match in the headline gives its points so far too,
  and in a round of two weeks says which weeks they are from. A team outside the bracket,
  or knocked out of it, still sees the bracket and the table. With made-up teams, once
  yours is out:

  ```
    Your team is out of the running for the title.
    ...
    Each match on the way to the title:
      Round 1, in week 15: Sixth Team beat Synthetic Squad (you), 110.25 to 101.50.
      Round 1, in week 15: Fourth Team against Fifth Team, 50.00 to 40.00 so far. Chance to win it: Fourth Team 75%, Fifth Team 25%.
      Round 2, in week 16: First Seed against Sixth Team. Chance to win it: First Seed 75%, Sixth Team 25%.
  ```

  Before the playoffs, while the regular season's games left can still seed it, the
  bracket is left out.
- Before the playoffs start, the chance to win the title takes in every bracket the
  regular season's games left may seed, as the chance to make the playoffs below
  describes. Where that chance is left out, it uses the bracket Sleeper has filled from
  the standings as they are, says the games still to play can change it, and says so when
  that bracket leaves your team out.
- A best-ball league is skipped, and so is a league without playoffs. A
  [guillotine league](#guillotine-leagues) has no playoffs either, best ball or not, and gets
  the chance to be the last team left in their place, below.
- A league that re-seeds its bracket after each round plays its first round as drawn,
  then pairs the best seed left with the worst in every round after it. The title chance
  follows that: it goes over every way each round may end, and the seeds come from the
  standings by record and then points, as Sleeper seeds the bracket. The next match is
  named once Sleeper has set its teams, and so is each match of the bracket. The title
  chance is left out, with the reason, where the bracket's first round does not match the
  standings, the league has divisions, Sleeper does not say how many teams make the
  playoffs, or the bracket's rounds do not pair the teams left in them; a team that is
  out, and the winner once the final is played, are still named.
- `--league` looks at one league and `--source baseline` uses the baseline's projections.
  It has no `--week`: it looks ahead from the week it is now.
- The output is real league data, other teams included, so it stays out of the
  repository.
- The web app's league page shows the same figures and words on its Playoffs tab.

While the regular season has games left, it also gives each team's chance to make the
playoffs. With made-up teams, in the last week of the regular season, and the title
chance after it left out:

```
Synthetic League (2026): Synthetic Squad
  Chance to make the playoffs: 71%.
  4 of 8 teams make it, after the games of week 14.
  Each team's record and points, with its chance to make the playoffs:
    Team                                      Record    Points  Playoffs
    Rival Squad                                 10-3   1512.40      100%
    Placeholder Pros                             9-4   1478.15      100%
    Synthetic Squad (you)                        7-6   1402.88       71%
    Sample Sluggers                              7-6   1376.02       64%
    Fixture Foes                                 6-7   1421.30       52%
    Made-Up Mavens                               6-7   1350.66       13%
    Test Titans                                  4-9   1298.74        0%
    Demo Dynamos                                3-10   1240.12        0%
```

- The standings are Sleeper's: each team's record and the points it has scored. Teams
  rank by record, then by points scored, which is how Sleeper fills its bracket.
- The games still to play are the ones Sleeper lists, each team's score in them is
  figured as `matchups` figures it, and the rest of the season is played out 20,000
  times. The points that break a tie leave no exact sum to work out, so this one is a
  simulation, from a fixed seed: the same standings and lineups give the same chances.
- A team is shown at 0% or 100% only when its wins alone settle it. Otherwise a chance
  stays above 0% and below 100%, because a simulation cannot rule a team in or out.
- When the bracket gives byes, the report adds the chance of a first-round bye, and says
  your own while one is in your reach. A league that also plays the median each week
  counts that game too.
- It is left out, with the reason, for a league with divisions, a league whose standings
  do not match the weeks played, a week Sleeper has not paired every team in, and a
  bracket that does not follow the standings by record and then points.
- Each run of the games left ends in a seeding, and the title chance through each one
  is worked out exactly, as above, then weighted by how often the runs end in it. So the
  title chance counts the chance to make the playoffs and where a team would be seeded.
  Who plays whom first waits on those games, so no next match is named before the
  playoffs. A team whose wins leave it out has no title chance.

### The last team left, in a guillotine league

A [guillotine league](#guillotine-leagues) has no playoffs: it cuts the lowest score each
week until one team is left. `playoffs` gives the chance to be that team in place of the
chance to win the title, with each team's chance to survive the next cut. With made-up teams,
four of them left in week 15:

```
Synthetic League (2026): Synthetic Squad
  Chance to be the last team left: 12%.
  Chance to survive week 15's cut: 64%. 4 teams are left and one is cut each week, so the last two play in week 17.
  Each team left, with its points so far and its chance to survive week 15's cut and to be the last team left:
    Team                                        Points  Week 15  Last left
    Fourth Team                                1512.40     >99%        61%
    Rival Squad                                1466.68      82%        18%
    Synthetic Squad (you)                      1450.62      64%        12%
    Third Team                                 1398.28      54%         9%
```

- The chance to survive the next cut is worked out as `matchups` works it out, exactly
  outside a best-ball league (below), and in the week it is now it is the one `matchups`
  gives with your lineup as set. The weeks after it, to the week the last two teams play,
  are played out 20,000 times from a fixed seed, cutting the lowest score each week, a tie
  broken at random. Your chance to be the last team left is your chance to survive the next
  cut times the share of the runs in which you survive it that end with your team as the
  last, so it never says more than the chance to survive the next cut does, and with two
  teams left it is that chance.
- Every team counts as `matchups` counts it this week: as its lineup is set, with the
  points so far. In a later week every team, yours included, counts with the lineup
  `start-sit` would set from its roster as it is now, with today's injury statuses. The
  players a cut team leaves on waivers count for no team. One team is taken to be cut each
  week, as [Guillotine leagues](#guillotine-leagues) describes.
- The points are each team's points so far, from Sleeper's standings. The teams are listed
  the likeliest to be the last first.
- The chances are from the week of the next cut. That is the week it is now while its games
  are still to play. Once they are over and Sleeper has made its cut, before Sleeper's week
  moves on, they are from the week after, and the report says so. Before the league's first
  week they are from that week, and the report says so too. Where Sleeper's week moves on
  before Sleeper has made the cut, one of the teams with players will not play the week it
  is now, so the report gives no chances and says "Sleeper has yet to make week 15's cut, so
  the teams left in week 16 are not known yet.", as `matchups` gives no chance then either.
- Where at one cut a week the teams left would play after week 17, the chance to be the
  last team left is left out, with the reason, since no week after week 17 counts in a
  league without playoffs. The chance to survive the next cut is still given.
- A team Sleeper has cut is told so, and still sees the teams left with their chances.
  Once one team is left, the report says it has won the league: "Your team is the last one
  left: it has won the league." During the draft and once Sleeper lists the league as
  complete, it says when the last two teams play, as
  [Guillotine leagues](#guillotine-leagues) describes, and while your team has no players
  yet, as before the draft, that it has none.
- In a best-ball league the next cut's week counts each team by its best lineup of the week,
  as `matchups` counts it, so the chance to survive it is the one `matchups` gives, and the
  runs draw each team's score that week around its best lineup's, with its spread. That holds
  after a cut and before the league's first week too, from each team's roster as it is now.
  The weeks after it count every team with the lineup the start/sit engine would set, as
  above. The report says how the next cut's week is worked out, and, where the chance to be
  the last team left turns on a later week's cut, "Later weeks count each team with the
  lineup the start/sit engine would set, not its best lineup of the week, which undercounts
  every team, and most of all a team with a deep bench." In a made-up league of 18 teams in
  week 1 with 16 players each, `playoffs` takes about 3.1 seconds, against 2.7 for the same
  league without best ball.

## Exposure

`sportstools exposure` shows what rides on each NFL game this week, across every league
and your open bets: your starters in it, your opponents' starters in it, and the bets in
your log on it. With made-up players and bets, on a Thursday:

```
Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the bets stand

Open bets: 4, with $35.00 of your own money on them.

Games still to finish
  DAL at KC, Sun Dec 20, 1:00 PM EST
    For you: 37.5 points to come
      Quinn Backer (QB, KC): 18.0 in Second League (chance to win 27% to 92%) and 19.5 in Synthetic League (chance to win 39% to 81%)
      Kick Booter (K, KC): no projection in Synthetic League
    Against you: 12.0 points to come
      Rival Back (RB, KC): 12.0 in Synthetic League (chance to win 81% to 39%)
    Open bets: $30.00 of your own money, to win $26.88
      #1 Kansas City Chiefs -6.5 -110 at FanDuel, $20.00
      #4 Bench Runner Over 60.5 (player_rush_yds) -115 at FanDuel, $10.00
    Bets across more than one game: $5.00 of your own money, to win $12.50 if every leg wins
      #3 Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00, across DAL at KC and BUF at MIA
  BUF at MIA, Sun Dec 20, 4:25 PM EST
    For you: 9.0 points to come
      Wade Receiver (WR, MIA): 9.0 in Synthetic League (chance to win 39% to 81%)
    Against you: 30.0 points to come
      Rival Wideout (WR, MIA): 16.0 in Second League (chance to win 92% to 27%)
      Rival End (TE, MIA): 14.0 in Synthetic League (chance to win 81% to 39%)
    Open bets: $0.00 of your own money, to win $15.00
      #2 Miami Dolphins moneyline +150 at FanDuel, $10.00 bonus bet
    Bets across more than one game: $5.00 of your own money, to win $12.50 if every leg wins
      #3 Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00, across DAL at KC and BUF at MIA

Players in more than one lineup or bet, and props on players in no lineup
  Quinn Backer (QB, KC): for you in Second League (18.0; chance to win 27% to 92%) and Synthetic League (19.5; chance to win 39% to 81%)
  Bench Runner, in no lineup, in DAL at KC: 1 open bet on him (#4): $10.00 of your own money, to win $8.70

Leagues left out
  Third League: Sleeper lists no opponent for this team this week.
```

- Each starter counts for the points he still has to score under that league's scoring,
  as `matchups` counts them: his projection, or in a game that is on, the share of it for
  the time left. Both lineups count as they are set now. A starter on a bye, ruled out or
  without an NFL team rides on nothing and is left out, as is a game that is over. A
  league that `matchups` skips is left out for the same reason.
- **Chance to win.** The two chances after a starter's points are your chance to win
  that matchup if he scores one spread below his points, then one spread above them, the
  spread `matchups` counts for him. The further apart they are, the more his score moves
  the matchup, so within a game the starters who move it most come first. For a starter
  against you the first is the higher. A starter without a projection moves nothing, and
  where both chances read the same, as in a matchup all but decided, they are left out.
- **A league that cuts the lowest score each week.** In a
  [guillotine league](#guillotine-leagues) no one team is your opponent, so only your own
  starters are listed, and the two chances are your chance to survive the week's cut, as
  `matchups` counts it, with him one spread below and one spread above his points, as in
  "Rush Carrier (RB, DAL): 4.9 in Synthetic League (chance to survive the cut 2% to 12%)".
  The notes say so.
- **Players in more than one lineup or bet** lists anyone in two places or more: the
  week's lineups, yours or your opponents', the props on him and the parlays with a leg on
  him. Each shows the leagues he starts in for you and against you, with the two chances in
  each, and his open bets with your money on them. A prop on a player in no lineup is listed
  there too, under his name and the game it is on, and so is a parlay with a leg on him.
- **Bets.** An open bet counts on a game that kicks off on the bet's day when every team
  its game names, by nickname such as "Chiefs", plays in that game. A bet logged with
  `bets add --game` always does. One logged without a kickoff, or on another week or
  sport, is listed apart, and so is one on a game that is over and not yet settled. "Of
  your own money" leaves out bonus bets, which put none at risk; "to win" is the profit,
  without the stake back. The log is `SPORTSTOOLS_BETS_FILE`, as for `bets`; without one,
  only the lineups count.
- **Parlays.** A bet across more than one game, such as a parlay with legs in two games,
  counts whole on each of its games still to finish, since losing any leg loses it all,
  with what it would win if every leg wins. Its money is listed apart from the bets on the
  game alone. A parlay whose legs are matched to games, as one logged from the Promotions
  page has them, counts on each NFL game of the week that a leg is on, by that leg's own
  game, kickoff and sport, and its line says how many legs are on none, such as one in the
  NBA. One with no leg matched goes by its words: every team its game names must play this
  week, and it must kick off on the day of one of its games, so log it with the first or
  the last leg's kickoff.
- **Players in a parlay.** A parlay is listed under each player one of its matched legs is
  on, by that leg's own game and the rules for props below, and once for each player however
  many legs are on him. Its money is on every leg and not on him alone, so it is counted
  apart from the bets on him, as in "1 open parlay with a leg on him (#3): $5.00 of your own
  money on all its legs, to win $12.50 if every leg wins". A leg on a game of another week or
  sport, or on one that is over, is on no player here, and a parlay with no leg matched names
  none.
- **Props.** A prop logged with `--player` counts on its player as well as on its game,
  when he starts in one of the week's lineups in that game. His name is matched in full,
  whatever its case, punctuation or a suffix such as Jr. An NFL prop whose game is in your
  own words and names no team, such as `--event "Passing yards"`, is tied to the game
  through its player, when it kicks off that day. A prop on a name two starters share
  counts on its game alone. For a prop logged without `--player`,
  `bets player 3 "First Last"` names the player of bet 3.
- `--league`, `--week` and `--source baseline` work as for `matchups`.
- It shows what rides where and gives no advice on it. The output is real league and bet
  data, so it stays out of the repository.

## Waivers

`sportstools waivers` ranks up to five free agents worth picking up in each league, each with
the player to drop for him where the roster is full, as moves you can make together. With
made-up players:

```
Synthetic League (2026), week 15: Synthetic Squad
  Waiver targets for weeks 15 to 17
    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +16.1 points, >99% to add points
         - Suggested bid: $27 of the $63 you have left.
         - Week 15: starts at FLEX for a projected 18.5 points, and Flex Option leaves your lineup (+8.7).
         - Week 17: starts at FLEX for a projected 18.5 points, and Flex Option leaves your lineup (+7.5).
         - Dropping Tad Ender costs your lineup nothing in these weeks.
         - Cover for injuries (-0.2): with this move your bench saves 0.2 points less over these weeks when a starter misses a game after this week, at the chance that one does: 6% in week 16, rising to 9% by week 17. The total counts it.
    2. Add Spare Back (RB, GB), drop Flex Option (WR, GB) [Questionable]: +5.1 points, 89% to add points
         - Suggested bid: $8 of the $63 you have left.
         - Counted with move 1 made first.
         - Week 15: starts at RB for a projected 8.5 points, and Rush Carrier leaves your lineup (+3.5).
         - Week 17: starts at RB for a projected 8.5 points, and Rush Carrier leaves your lineup (+3.5).
         - Dropping Flex Option costs your lineup nothing in these weeks.
         - Cover for injuries (-2.0): with this move your bench saves 2.0 points less over these weeks when a starter misses a game after this week, at the chance that one does: 6% in week 16, rising to 9% by week 17. The total counts it.
         - Trending on Sleeper: added 2,600 times in the last 24 hours.
  Most added on Sleeper and free in this league
    New Signing (RB, KC): 700 adds in the last 24 hours. He has no projection.
```

- **The points** are what the move adds to your best lineup, summed from this week to the
  last week of the league's playoffs. That week comes from the league's settings: week 17
  in most leagues, 16 in one whose four-team playoffs start in week 15, and 18 in one whose
  final lasts two weeks. Where the settings do not say, it is week 17. In a
  [guillotine league](#guillotine-leagues) it is the week its last two teams play, and each
  week after the next cut's counts at the chance your team is still in then. The sum
  covers this week and the rest of the season, favours your weakest positions, because a
  pickup there takes a slot from your weakest starter, and counts byes on both sides. A free
  agent who would only sit on your bench adds nothing.
- **The drop** is the player whose loss costs your lineup least over those weeks. With an
  open roster spot nobody is dropped. A player with no projection, one ruled out by
  injury and one whose game has started are never suggested as the drop.
- **The moves fit on your roster together.** The first is the move that adds most to your
  roster as it is. Each after it is counted with the moves above it made: their pickups
  are on your bench, their drops are gone and their open roster spots are used, and it
  says so: "Counted with move 1 made first." So no two moves drop the same player or fill
  the same open spot, a player picked up above is never the drop, and a move that no
  longer clearly adds points once those are made is left out. The first two are checked as
  a pair: each of the two moves that add most to your roster as it is is counted with
  the best move after it, and when another pair adds clearly more than the best move and
  the best after it, more by a margin outside the same coin-flip range, that pair comes
  first, and its first move says so: "Listed first with move 2: together they add 5.8
  points more than adding Spare and the best move after it." The moves after the second
  are still chosen one at a time, so a set of three or more is not always the best.
- **No move this week** is a normal result. A target is listed only when the move adds
  points and the probability that it does is more than 5 percentage points from 50%, or,
  in a dynasty league, when it is a stash.
- **The bid**, in leagues with a waiver budget, is a rule of thumb from the size of the
  gain this season: at most half of what you have left. Each bid below the first is
  worked out the same way from your whole budget, as if no bid above it were placed, so
  together the bids can come to more than you have, since not every claim wins. Sleeper's
  help pages say it settles the claimed players from the highest bid down, and that a
  claim is invalid when you do not have enough budget for it. So a move lower in the
  list that bids more than one above it is settled first. In the league's last week
  of playoffs, or the week a guillotine league's last two teams play, a bid can be all of
  it, in a dynasty league too, because the budget is taken to start again each season, so
  what is left after that week is worth nothing. Sleeper's
  help pages say that it neither resets a budget nor rolls it over between seasons on its
  own, and that the commissioner resets it. The owner said on 2026-12-21 that their dynasty
  league's budget resets each season. That any other league's does is taken as given, and
  has not been checked. A bid over half says why. A bid is never more than a dollar over
  the most any other team with players and a manager has left, teams out of the playoffs
  included, since they can still claim, and then it says so: "No other team with players
  and a manager has more than $5 left." A team Sleeper shows without players, as it does
  one knocked out of a league that drops a team each week, is not counted, and neither is
  a team nobody manages, with no owner and no co-owner, since it cannot bid. Each team's
  budget left is the league's budget less what Sleeper says the team has used. The bid
  knows nothing about the seasons after this one.
- **This season's claims in the league.** `waivers` reads the league's transactions from
  week 1 to this week, as [`review waivers`](#waiver-moves) does, and each bid's line says
  how it compares with the claims that went through and that another team also bid on: "Of
  the 9 WR claims this season that another team also bid on, $14 would have beaten the
  winning bid in 6. The dearest went for $31." The claims are those of the player's
  position once it has 5 of them, or else those of every position, and with fewer than 5
  in all the line says nothing of them. A bid equal to a winning bid does not count as
  beating it, since Sleeper's transactions do not say how a tie was settled. The bid itself
  does not change with them, as the owner chose on 2026-12-24: the players worth a big bid
  draw more than a position's past claims.
- **In a league without a waiver budget** each move says where you stand in Sleeper's
  waiver order, from its rosters call, and how many of this season's claims at the
  player's position, or at any position, had another team claiming the same player: "Your
  waiver priority is 3rd of 12. Of the 14 WR claims this season, 2 had another team
  claiming the same player." Sleeper's help pages say that with rolling waivers a claim
  can lower your rank for later claims, and its documented API does not say which kind of
  order a league uses, so whether to use your priority is yours to judge.
- **Sleeper's trending adds** are not mixed into the points. They settle ties and are given
  as a reason. The most-added free agents the projections do not rate are listed apart,
  because a wave of adds is often the first sign of a change in a player's role.
- **In a dynasty league** each move also counts what the players are worth after this
  season, from `sportstools values`: the target's later value less the drop's, shown after
  the points as "+12.5 after this season". The drop is the player who costs least this
  season and after it together among the moves worth listing: a cheaper drop that would
  leave the move without a clear gain is passed over, and the reason says so. A move that
  costs more later than it adds now is left out, and the targets are ranked by both. A
  free agent is kept among those looked at unless enough others are projected for as many
  points each week and are worth as much later. A player who does not clearly add points
  this season is suggested as a stash, shown as "stash for later seasons", only when the
  move adds at least 60 points this season and after it together (a margin at which about
  two in three such swaps paid off on past seasons) and more after this season than it costs
  in it. A free agent ruled out
  by injury can be a stash too, and the reason says he adds nothing this season until he
  is back. A player with no later value (no birth date or age from Sleeper, or a position
  the age curves do not cover) counts as 0 after this season, and the reason says so. With `--seasons N` the note says how many seasons are
  counted. The HTML page and the web app show the same verdict as the terminal.
- **Once a league's championship is over**, after the last week of its playoffs or once
  Sleeper lists the league as complete, the report says so and suggests no move, in a dynasty
  league too. Sleeper's help page "Waivers for the offseason" says that a move made after the
  championship and before the league is moved on to the next season does not carry over to
  it, so the report says that moves open again in the next season's league. The owner chose
  on 2026-12-24 to follow Sleeper's rules here. In most leagues this is week 18. Sleeper's
  help page "Can I set a lineup after our championship has ended?" says that a league can be
  renewed for the next season as soon as its championship is over, so once a dynasty
  league's championship is over and it has been renewed, `waivers` and the Waivers tab show
  the renewed league in its place, in the NFL's last weeks too. Between seasons `waivers`
  says the same of each league of the season just played that it shows. Until the next
  season has a week 1, when you have a dynasty league it shows every league
  of that season, but a dynasty league renewed for the next one, which it shows as the
  renewed league; with no dynasty league it says that the regular season is over, as the
  other weekly commands do. Once the next season has a week 1, it shows that season's leagues
  from week 1, and of the season just played only each dynasty league not renewed yet. Where
  a league's settings don't say when its playoffs end, as in a league without playoffs, week
  17 is taken as its last, so its championship counts as over from week 18, and week 18 never
  counts.
- **In a dynasty league renewed for the next season**, from its renewal on, `waivers` and the
  web app's Waivers tab list up to five stashes in the renewed league until that season has a
  week 1, then its pickups as usual. A league renewed before the NFL's regular season is over
  is headed with its name and no week, as between seasons, and its Waivers tab answers at the
  address of either league. The stashes count only the seasons to come, as
  [`values`](#between-seasons) does then: the free agent worth most then goes with the player
  on your roster worth least, and open roster spots are filled first. Each move has to add at
  least 60 points with the moves above it made, as a stash does during the season, and a
  player with no later value is never the drop. Pairing the free agents with your players and
  open spots another way can list more moves of 60 points or more each, up to five, but they
  add less than 60 points over the moves listed for each move more. A sixth move is left off
  even when it would add 60 points or more. No bid is suggested, because a bid goes by the
  points a move adds in a season's weeks. With `--seasons N` the line above the stashes says
  which seasons count. Between seasons `--html` needs a week, so it gets the answer
  `start-sit --html` gets. Before then its page shows the renewed league's moves under the
  lineup of the league it was renewed from, after a line that names the renewed league.
- **Before the renewed league's draft** no move is suggested while its adds are taken to be
  closed, and the report says that adds open after the draft. Sleeper's help page "Can I trade
  during a draft?" says that "Once any draft begins, all rosters become locked", so no move is
  suggested while a draft of the new season is under way, whatever the league's settings. Its
  page "Waivers for the offseason" names keeper and dynasty leagues together, says that "During
  the offseason, only Custom Daily Waivers apply", and says: "If your rookie/supplemental draft
  has already been scheduled for the upcoming season, you'll also need to enable Allow Moves
  Pre-Draft in order for teams to continue making transactions." Its other pages speak of a
  scheduled draft as one with a date and time set: the page on changing a draft's date is about
  "the date and time of your scheduled draft", and the page on a keeper deadline says "You will
  need to set your draft date and time first". So moves before the draft need that setting only
  once the draft has a date. Sleeper's API does not say which setting is "Allow Moves
  Pre-Draft", so that rule rests on one league's history and a setting Sleeper does not
  document: the owner's dynasty league, whose `offseason_adds` is 0 in each season from 2021 to
  2026, took no free-agent add or waiver claim from its renewal to the last pick of its rookie
  draft in 2024, 2025 and 2026, though drops and trades went through, and its first add came
  within two minutes of that pick. Whether those drafts had a date for the whole of each of
  those times is not recorded. Where a renewed league's draft of the new season is not over and
  has a date, its `offseason_adds` is 0 and your team in it has players, the report suggests no
  move until the draft is over, as long as the new season has not begun. That holds in a
  dynasty league from its renewal on, and in a keeper league, or any other renewed league where
  your team has players, once the new season has a week 1: until then a league that is not a
  dynasty league is shown as the season just played left it. The rule is applied to keeper
  leagues without having been seen in one: the help page's line on moves before the draft
  speaks of a rookie or supplemental draft, and does not say whether the same holds before a
  keeper league's draft. Whether a renewed keeper league lists last season's rosters before its
  draft was not checked against a real league either. A team with no players gets no pickup in
  any league, so it is told that, with no line on the draft. With any other value of
  `offseason_adds` the tool cannot tell, so before a draft with a date it lists the moves and
  says that they may have to wait for the draft. Before the draft has a date only the league's
  daily waiver settings apply, which Sleeper's API does not document, so the moves are listed
  with a line that they may not be open yet, whatever the league's `offseason_adds`. A draft's
  date is read from its `start_time`, which docs.sleeper.com shows only with an example value:
  it does not say what Sleeper sends before a date is set, and no such answer has been seen. If
  Sleeper gives a draft with no date a start time all the same, the draft is read as having a
  date. A draft is read as under way while Sleeper lists its status as `drafting`, which
  docs.sleeper.com lists only among a league's statuses. The page on a keeper deadline says
  that "the commissioner can begin the draft at any time, and then pause it immediately", and
  docs.sleeper.com does not say what status a paused draft has: a draft listed with any status
  but `drafting` is read by its start time, as a draft still to come is. With more than one
  draft of the new season not over, one under way or one with a date is enough. Nothing shows
  either whether a league with no draft of the new season listed takes adds, so its moves are
  listed too, with a line that they may not be open yet. In a keeper league the moves are
  pickups from week 1, not stashes, since only a dynasty league counts the seasons after this
  one.
- **A free agent on injured reserve** is counted from the first week he may play. Since
  2022 a player on injured reserve has to miss four of his team's games, and nflverse's
  weekly rosters say which week he went on it. No documented source says when he will
  be back, so each week counts his projection times the chance that he has come back by
  then: 19% in the first game he may play, then 16% of those still out in the second and
  9% in each of the next four, and none after. Those chances come from players who had
  scored 4 PPR points a game or more before going on injured reserve, in 2022 to 2024;
  about 6 in 10 did not play again that season. On 2025 and 2026 they expected those
  players back for 183 of the 482 games they were allowed to play, and they were back for
  182. Counting a share of his points is less than he adds once he is back, so he is not
  suggested on points he may not score, and the reason gives the week he went on injured
  reserve, the first week he may play and his chance to be back by the last week shown.
  Any other free agent ruled out by injury is not suggested for this season.
- **A player's worth as cover for an injury** counts. In each week after this one, every
  quarterback, running back, receiver and tight end in the best lineup has a chance of
  missing his game, whatever the reason: 5.5% a week ahead, 8.7% two weeks ahead, rising to
  26.5% fourteen weeks ahead. When one misses, the best lineup without him takes his place,
  so a bench player who would fill in saves points. A move's points count what it changes
  in those savings: a drop who would fill in costs his worth as cover, a pickup who would
  only sit can be worth adding for it, and a pickup who starts counts his own chance of
  missing. The reasons say what cover adds or costs. For a pickup who would only sit, the
  percentage is the chance that a starter he would fill in for misses a game and he then
  outscores whoever fills in now, so it is low though the move is listed. This week has no
  such chance, since
  its injury report says who is ruled out. The chances were measured with
  `scripts/cover_chance.py` on nflverse's weekly statistics, snap counts and injury
  reports: starters who played in a week and were not listed out or doubtful before it,
  and whether they had an offensive snap in each later game. Fitted on 2013 to 2020, they
  expected 5,173 of the later games in 2021 to 2025 to be missed, and 5,001 were; the
  chances kept are those of 2013 to 2025 together. Each player misses on his own, and
  players missing the same week are counted together, however many there are, so a bench
  player who would fill in for two or three starters at once is worth a little more and
  one who would miss the game too a little less. In a league whose flex slots overlap,
  such as a WR/RB flex beside a WR/TE flex, two at a time are counted and three or more
  are not. Kickers count too, at their own chances, measured the same way
  from 2013 to 2025 with a special-teams snap standing for a game played: about 1.4% a
  week ahead, rising to 12%, so a backup kicker is worth a little as cover. That share
  moves a lot from season to season (0.3% of later games in 2014, 14% in 2024), and recent
  seasons ran above it, so it likely counts them a little low. A defense always plays, so
  a second defense is worth nothing as cover. Individual defenders count at the same chances
  as the other players, with a snap on defence standing for a game played: fitted on 2013 to
  2020, those chances expected 4,445 of their later games in 2021 to 2025 to be missed, and
  4,210 were, nearer than a fit of their own (3,767).
- A dropped player's worth next season in a keeper league is not counted, so look at the
  drop before you make it.
- A team with no players gets no targets. In a league that drops a team each week, Sleeper
  shows a team that is out without players, and such a team can claim nobody. In a
  [guillotine league](#guillotine-leagues) in play, such a team is told it has been cut.

`--html FILE` writes the same page as `start-sit --html`. The trending data is Sleeper's.

## Player values

`sportstools values` gives each player's worth in each league for the rest of the season:
the expected points he scores from this week to the league's last week (that of its playoffs,
or week 17 where its settings don't say, or in a [guillotine league](#guillotine-leagues) the
week its last two teams play), minus what a replacement player at his position is
expected to score over the same weeks. With
made-up players and `--top 4`, in a league of two teams whose QB and SUPER_FLEX slots start
every quarterback there is:

```
Synthetic League (2026): Synthetic Squad
  Values for weeks 15 to 17, with 2 teams.
  Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); TE 0.0 (the 3rd best); WR 10.3 (the 5th best).

      Your players                             Points   Value  Plays
      Quinn Backer (QB, KC)                      54.5   +54.5   3 wk
      Sam Signal (QB, BUF)                       45.0   +45.0   3 wk
      Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk
      Tad Ender (TE, DET)                        19.3   +19.3   2 wk
      Rush Carrier (RB, DAL)                     14.9   +14.9   3 wk
      Flex Option (WR, GB) [Questionable]        20.7   +10.4   2 wk
      Last Man (WR, DAL)                         10.3    +0.0   3 wk
      Not valued: 2 with no projection or no slot to start in.

      The 4 most valuable in the league        Points   Value  Plays
   1. Quinn Backer (QB, KC)                      54.5   +54.5   3 wk  yours
   2. Sam Signal (QB, BUF)                       45.0   +45.0   3 wk  yours
   3. Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk  yours
   4. Sore Catcher (WR, BUF) [Out]               45.8   +35.5   2 wk  free agent
```

- **The replacement player** is the best one the league leaves out of its lineups when
  every team fills every starting slot. Slots that take one position are filled first,
  then FLEX, SUPER_FLEX and the like, the one taking the fewest positions first, each with
  the best player left at any position it takes. So a league of 12 teams with one QB slot
  starts 12 quarterbacks and the 13th best is the replacement, and a SUPER_FLEX slot raises
  the bar at quarterback as far as quarterbacks win it.
- **Each league's own** scoring, starting slots and number of teams go in, so a player can
  be worth more in one league than another. In a [guillotine league](#guillotine-leagues) in
  play only the teams left fill their lineups, so the bar falls as teams are cut, and each
  week after the next cut's counts at the chance your team is still in then, for every
  player and the replacement player alike, so a value is what a player is worth to you.
- **Plays** is how many of the weeks he is expected to play. A week on a bye, or ruled out
  this week as out or doubtful, counts nothing, and he counts in full in the later weeks.
- **A player on injured reserve**, rostered or a free agent, counts as the waiver wire counts
  a free agent on it: from the first week he may play, each week at his projection times the
  chance that he has come back by then, as [`waivers`](#waivers) says. He is shown as
  `Sore Catcher (WR, BUF) [IR, week 15: 38%]`: he may play from week 15, with a 38% chance
  to be back by the last week shown, and Plays counts the weeks he may play. His later
  seasons go by his projection in full. One whom the weekly rosters do not show going on
  injured reserve this season, and the other statuses that rule a player out, count nothing
  in any week. The trade analyzer shows his value the same way, but its lineups still count a
  player on injured reserve on either team as out.
- A team defence has no age, so in a dynasty league it counts this season only. An individual
  defender has one, so his value follows his position's age curve.
- Outside a dynasty league the values cover this season only, so in a keeper league a
  player can be worth more than he shows.

`--top N` lists that many of each league's most valuable players (20 by default), or every
player with a value when the league has fewer. The [trade analyzer](#trade-analyzer) shows
the same values beside what a trade does to each team's lineups, and the
[web app](#web-app)'s league page has a Values tab with what this command prints.

### Later seasons, in a dynasty league

In a dynasty league (Sleeper's league type 2) the values add the seasons after this one,
for as long as each player is projected to play. `Seasons` is how many seasons he is
expected to play after this one, `Later` is what he is expected to add over the
replacement player in them, and `Total` is that and this season's value together; the list
is sorted by `Total`:

```
      Your players                             Points   Value  Plays Seasons    Later    Total
      Quinn Backer (QB, KC)                      54.5   +54.5   3 wk     8.9  +1124.3  +1178.8
      Last Man (WR, DAL)                         10.3    +0.0   3 wk       -        -     +0.0
```

- Each season carries forward his points a game if he plays, as projected now, by the
  growth at his position and age, and the chance that he still plays by the survival
  there. It counts that chance times the points a game he adds over the replacement
  player's, for the share of its games (16 before 2021, 17 since) that players at his
  position and age went on to play. Later seasons are not discounted.
- What he adds in a season is an average over how he may do, going by how far past players
  scored from the points a game carried to them. A team starts him in the seasons he turns out
  better than a replacement player and leaves him out in the others, so a player expected to
  score less than the replacement player still counts for the chance that he beats him. For a
  kicker it goes by how far past kickers' projections moved instead, which is much less, since
  most of a kicker's good season is luck.
- `Seasons` is the sum of those chances, up to the oldest age at which a player at his
  position has had a season that counts in the data: QB 45, RB 37, WR 41, TE 37 and K 47.
- The replacement player's points a game are found the same way as this season's
  replacement level, from every player's points a game.
- His age is his age as the season started, from Sleeper's birth date, the age the curves
  are indexed by. Sleeper's age stands in when it has no birth date, and a player with
  neither, or with an age under 18 that can only be wrong, has no later value, shown as
  `-`.
- `--seasons N` counts at most N seasons after this one, for `values`, `waivers` and
  `trade`. The web app has no such cap: it counts every season.
  `Seasons` still shows the whole projection. [Rookie picks](#rookie-picks-in-a-dynasty-league)
  have no value with it.

```bash
uv run sportstools values --seasons 3   # count at most three seasons after this one
```

The age curves are fitted on nflverse's regular seasons from 1999 to 2025 and kept in
`src/sportstools/values/curves.py`. For each position (QB, RB, WR, TE, K) and age, they
take every player-season of at least 6 games and 5 half-PPR points a game, with each age
pooled with the ages either side, and split next season's points into three:

- Survival: the share of those players who played at least one game the next season, each
  counted with his points a game, so the better players weigh more.
- Growth: among them, next season's points a game played over this season's points a game:
  how well they played in the games they played. It is carried from season to season.
- Availability: among them, the share of their team's games they played the next season,
  weighted by their points a game then. It takes in injuries and lost jobs, and is taken
  once in each season, so the games a player misses are not counted again the next.

The same fit takes the spread: how far the players near the starters of a 12-team league were,
one to five seasons on, from the points a game carried to them, as a share of the replacement
player's. The fifth season's goes for every season after it. Kickers' spread is fitted apart,
by the script below.

Only the ages with at least 40 player-seasons of their own are kept: QB 22 to 34, RB 21 to
31, WR 21 to 33, TE 22 to 29 and K 23 to 32. A younger player takes the youngest kept age.
The player-seasons older than the oldest kept age are pooled into one row used for every
older age: QB 35 and older (114 player-seasons), RB 32 and older (53), WR 34 and older
(77), TE 30 and older (122) and K 33 and older (213).

```bash
uv run sportstools age-curves                          # fit them again, 1999 to 2025
uv run sportstools age-curves --first 2012 --last 2025 # on the recent seasons alone
```

It prints every position and age with its player-seasons, survival, growth,
availability, their product and its standard error, marks the rows kept and gives the
oldest age and the spread at each position but kickers', so a new season can be compared
before `curves.py` is changed. `--last` has to be a season whose regular season is over, so a
season still being played is refused. It downloads about 27 seasons of statistics from
nflverse on the first run, then reads them from the cache.

A script checks the later values and the stash margin against past seasons, with the
curves fitted only on the seasons before each one. It reads the same nflverse statistics,
no league of yours, and prints only totals:

```bash
uv run python scripts/backtest_stash.py                  # valued at week 8, 2005 to 2020
uv run python scripts/backtest_stash.py --week 4 --ahead 3
uv run python scripts/backtest_stash.py --rate both --ahead 3 --last 2022
uv run python scripts/backtest_stash.py --without-spread # on the points a game carried alone
```

For each season from `--first` to `--last` it values the players near the starters of a
12-team league at `--week`, sets the later value projected for the `--ahead` seasons
after against what they added, and for each margin prints how often a stash of at least
that much paid off, how often it lost and how many free agents that rests on, on the
seasons before `--held-out-from` and on the ones from it. `--last` plus `--ahead` has to
be a season played in full, so a season still being played is refused. It takes under a
minute once the statistics are cached.

`--rate` says which points a game the players are valued from. `season`, the default, blends
a player's games so far with last season's rate. `usage` is what `sportstools values` starts
from: the usage model's projections for the weeks left, seeing only what was known at the
time. `both` prints the same tables for each, then the pairs of players the two put in
opposite orders and how often the season-long rate was right. The usage model reads snap
counts in the season valued and the one before it, and nflverse has them from 2013, so with it
the first season is 2014. The seasons after 2019, which it was not fitted on, are the ones held
out. It counts no spread for kickers.

Another script fits the kickers' spread, how far a kicker's own projection moves from one season
to the seasons after, and checks it on seasons it was not fitted on. It reads the same
statistics, no league of yours, and prints only totals:

```bash
uv run python scripts/kicker_spread.py           # about 10 seconds
uv run python scripts/kicker_spread.py --teams 8 # tried in a league of 8 teams
```

Its first row is the one in `curves.py`. For the check it fits the spread on the seasons to
`--fit-last` (2012), values the kickers of the seasons after, and sets the later values with and
without it against what they added in the next five seasons. It counts that two ways: with
hindsight, and week by week, for a manager who starts a kicker only when his projection is among
the best. On kickers valued in 2013 to 2020 the spread came closer both ways, with 12 teams and
with 8 (ROADMAP.md, Phase 7, Kickers).

### Between seasons

A dynasty league's values, and its [trades](#trade-analyzer), go on once its season is over.
They then count only the seasons after the one just played, and so do the stashes that
[`waivers`](#waivers) lists once the league is renewed. With made-up players:

```
Everlasting League (2027): Synthetic Squad
  Values for the seasons from 2027 on, with 2 teams. This league's 2026 season is over, so nothing of it counts.
  Replacement level, in points a game: QB 0.0 (the 3rd best); RB 0.5 (the 3rd best); TE 0.0 (the 3rd best); WR 3.4 (the 5th best).

      Your players                              Per game  Seasons    Later
      Quinn Backer (QB, KC)                         18.2      9.1  +1171.3
      Wade Receiver (WR) [Unsigned]                 17.8      8.3   +642.4
```

- **When.** From the week after the league's playoffs end, or from week 18 where its settings
  do not say when that is, as in a league without playoffs, or from when Sleeper lists the
  league as complete if that comes first. It lasts until Sleeper's leagues
  have moved on to the next season, its schedule is out and the league has been renewed for it.
  Then the values count that season from week 1 and the seasons after it.
- **Per game** is what a player scores in an average game, from the season just played and the
  one before it. Week 18's games are left out, because many starters are rested in it. No
  opponent, betting line, bye or injury is in it, so injured reserve takes nothing off, and the
  values stay as they were in week 18 until the next season's week 1.
- **A player with no NFL team** counts at his points a game, marked `[Unsigned]`, in case he is
  signed. He counts in every week until the next season begins, and nothing after that until he
  has a team: the `Not valued` line then says that he has none. Sleeper does not say who has
  retired, so check him yourself. One who played no game in the last season either has no value.
- **Ages** stay those of the season just played, and everyone is a year older once the next
  season's weeks are counted.
- **A renewed league** is read in place of the old one, so trades made since then count. One not
  renewed yet is read as its season left it, beside the next season's leagues once those have a
  week 1.
- **Any other league** says that its season is over, from the week after its last week (that of
  its playoffs, or week 17 where its settings don't say) or from when Sleeper lists it as
  complete, because its rosters do not all carry over.
- A team's [rookie picks](#rookie-picks-in-a-dynasty-league) go on counting. Once a rookie draft
  is over, a rookie taken in it counts what his pick is worth until he plays. A player who has
  yet to play in the NFL and was taken with no rookie pick has no value here.

This season's value goes as the league's last week ends. The later values can move then too: that
week's games are counted, and its opponent, betting line and injured teammates are no longer in a
player's points a game. In a league whose playoffs end before week 17, they move again as each
week after that ends, up to week 17, since its games are counted too. They move again at the
next season's week 1: week 18's games count again from then on, and everyone is a year older.
Naming a week or a season with `--week` or `--season` gets the answer the other commands give.

### Rookie picks in a dynasty league

After your players, `values` lists the rookie draft picks you hold, those you traded for
included, each with its later value on the same scale as a player's `Later`:

```
      Your rookie picks                           Later   Lowest  Highest
      2027 1st                                   +126.0    +99.6   +152.4
      2027 1st from Rival Manager                +126.0    +99.6   +152.4
      2027 2nd                                    +75.8    +71.3    +80.3
      2028 1st                                   +126.0    +99.6   +152.4
      ...
      Your 7 picks are worth +731.3 in all.
```

- **Which picks.** Those of the next three rookie drafts, and of a later one if a team has a
  pick of it that was traded. The league's draft for its own season counts until it is held,
  or until that season's first game kicks off, and while it is under way the picks already
  made are left out.
- **What each is worth** comes from what past rookies went on to do, as
  [What a rookie pick is worth](#what-a-rookie-pick-is-worth) says, for the pick's number in
  the draft and the league's own teams and starting slots.
- **Where in the round.** Once the order of a linear or snake draft is set, a pick is shown by
  its place, as `2027 1.03`, and counts that place alone. Until then the next draft's picks
  count where they are likely to fall, taking the draft to go in the reverse of the regular
  season's standings: the worst record picks first, and teams level on record are split by
  points scored. A snake draft turns round in the even rounds, so the worst record picks last
  there. A draft Sleeper doesn't list yet is taken to be linear or snake as the league's latest
  rookie draft was. Sleeper doesn't document how a league sets its draft order, so that is an
  assumption. While regular-season weeks are left, the places come from playing out the rest
  of the season, as `playoffs` does. Once the regular season is over they come from its final
  standings, and a pick the standings leave one place is shown as `2027 1st (likely 1.02)`.
  Between seasons, a renewed league's draft takes the previous season's final standings, when
  its teams are the same ones. A pick of a later draft, or of the next where the standings
  can't be read, could fall anywhere in its round, so it counts the plain average over the
  round. `Lowest` is what a pick is worth at the latest place it may fall and `Highest` at the
  earliest.
- **A later draft's pick** counts like one in the next: later drafts are not discounted, as
  later seasons are not.
- **How far to trust it.** It is an average over very different careers: about half of the
  rookies taken around the 8th pick added nothing in their first five seasons. The first pick
  is worth what it shows or more, and is the least certain. In past drafts the rookies taken
  with the first 12 picks went on to add more than players of about the same value did, most of
  all beside running backs, receivers and tight ends, and those taken later about as much. A
  rookie takes a roster spot once he is drafted, which his pick's worth does not count.
- **How many rounds** the draft has comes from the league's settings, or from its latest draft
  of ten rounds or fewer. Where Sleeper gives neither, no pick is valued and `values` says so.
  It says so too of an auction, which has no picks, and of a new league's first draft, which
  fills whole rosters and not with rookies alone.
- The players' values, their order and the list of the league's most valuable stay as they
  were: picks are listed on their own. Waiver targets do not count them.
- **Once the draft is over**, a rookie taken in it who has yet to play an NFL game counts, after
  this season, what his pick was worth, and nothing this season. A rookie is a player Sleeper
  lists in his first NFL season. `values` marks him with the
  pick, as `New Rookie (WR, KC) [pick 2027 1.01]`, with `-` under `Seasons`, and `trade`, the
  waiver wire's drops and the reviews count the same figure. Once he plays a game he is valued
  from his points a game, as any other player is. The drafts counted are the league's completed
  rookie drafts: a renewed dynasty league's drafts of ten rounds or fewer, as the
  [draft review](#the-draft) tells them. A keeper's pick, an auction and a rookie picked up
  as a free agent count nothing until he plays, and so does every rookie with `--seasons N`.

[`trade`](#trade-analyzer) takes picks beside players, and the web app's Values and Trade tabs
show them too. A keeper or single-season league has none.

### What a rookie pick is worth

A second script measures what a rookie draft pick is worth in a dynasty league, from what
the rookies of past NFL drafts went on to do. `values` and `trade` count
[a team's picks](#rookie-picks-in-a-dynasty-league) by what it found.

```bash
uv run python scripts/rookie_picks.py                 # checked on the drafts of 2014 to 2021
uv run python scripts/rookie_picks.py --split 2016    # fitted on more classes, checked on fewer
```

The league's Nth pick is worth what the Nth best prospect of an average class goes on to
add over a replacement player in his career, where the best prospect is told by position
and NFL draft pick alone, as known on draft day. Rookies who never played count, as having
added nothing. Because a player's `Later` is not quite what he goes on to add, each pick is
also put on that scale: it gets the `Later` of the players who went on to add as much as its
rookies did, in a league of the same size. The scale stops at the average of the best players,
those worth more than 200 points, so the first pick is shown as that much or more.

The script checks the picks, the scale and every trade of a pick for a player on drafts the
fit did not see. Then it fits on every class since 1999, and prints each pick's worth for
three leagues with its 90% range, and the rows that `src/sportstools/values/rookies.py`
holds. A `--split` before 2014 leaves too few seasons for an age curve at tight end, and one
before 2010 at quarterback too, so those players are left out of the check and it says so. It
takes about a minute once the statistics are cached, and prints only totals.

## Trade analyzer

`sportstools trade` looks at a trade you name before you make it: what it does for your
team and for the other team in it. Name each player you give with `--give` and each player
you get with `--get`, by name, a part of a name or Sleeper id. The players you get must all
be on one team, which is the other side of the trade. In a dynasty league either side can
give [rookie picks](#naming-a-rookie-pick) too. It looks at one league, so pass `--league`
if you have more than one. With made-up players:

```bash
uv run sportstools trade --league Synthetic --give "Rush Carrier" --get "Wire Wonder"
```

```
Synthetic League (2026), week 15: Synthetic Squad
  A trade with Rival Manager, counted over weeks 15 to 17.
  You give Rush Carrier (RB, DAL).
  You get Wire Wonder (WR, DET).
  Worth making: it clearly adds points to your lineups.

  For you: +1.9 points, 67% to add points.
    - Week 15: +3.8. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL), Flex Option (WR, GB) [Questionable].
    - Week 16: -5.0. Out: Rush Carrier (RB, DAL).
    - Week 17: +2.6. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL), Flex Option (WR, GB) [Questionable].
    - Cover for injuries (+0.5): after the trade your lineups are expected to lose 0.5 points less over these weeks to starters who miss a game after this week, at the chance that one does: 6% in week 16, rising to 9% by week 17. The figures count it.
  For Rival Manager: -21.2 points, <1% to add points. By these projections it costs them.
    - Week 15: -13.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).
    - Week 16: +5.0. In: Rush Carrier (RB, DAL).
    - Week 17: -13.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).
    - Cover for injuries (+0.9): after the trade their lineups are expected to lose 0.9 points less over these weeks to starters who miss a game after this week, at the chance that one does: 6% in week 16, rising to 9% by week 17. The figures count it.

  Value above a replacement player                    Value
    Give   Rush Carrier (RB, DAL)                     +14.9
    Get    Wire Wonder (WR, DET)                      +26.7
    In all you give +14.9 and get +26.7, a difference of +11.8.
```

- **The points** are what the trade adds to each team's best lineup, summed from this week
  to the last week of the league's playoffs, as a waiver pickup's are. Each week's lineup
  is the one the start/sit engine would set, so a player at a team's weakest position adds
  the most, and byes and injuries count week by week. Each team is set against its own
  roster, so one trade can help both teams. In a [guillotine league](#guillotine-leagues)
  each team's weeks after the next cut's count at its own chance to still be in then.
- **Cover for injuries.** In each week after this one, each quarterback, running back,
  receiver and tight end in a team's lineup has a chance of missing his game, the same
  chance `sportstools waivers` counts: 5.5% a week ahead, rising to about 1 in 4 three
  months ahead. The bench fills in for him, and the points count what the lineup is then
  expected to lose. So a player who would only sit adds what he saves as cover, and a trade
  that sends away a team's only backup at a position costs points. A drop is chosen with his
  worth as cover counted too. The line `Cover for injuries` says what the trade changes in
  what each team's lineups are expected to lose this way, when that rounds to a tenth of a
  point or more. Trading away a starter can lower it too, since a weaker starter costs less
  to lose. Players missing the same week are counted together, as `waivers` counts them,
  and kickers count at their own chances. A defense always plays, so it never counts as
  cover; an individual defender counts as the other players do.
- **The verdict** calls the trade worth making when it adds points and the probability
  that it does is more than 5 percentage points from 50%, not worth making when it costs
  points as clearly, and too close to call otherwise. The other team gets its own verdict,
  in a sentence after its figures.
- **The roster limit.** A team left with more players than its roster holds drops the one
  whose loss costs least, as a waiver target's drop is chosen; a player it gets is never
  the drop. A team whose roster was full and that ends up with open spots picks up the
  best waiver target for each, if one is worth adding, and he may have to be claimed on
  waivers first. A team with open spots already gets no pickup counted, because one worth
  making there is worth making without the trade.
- **Reserve and taxi.** A player on either list counts in no lineup. One who changes hands
  goes on the same list at his new team if it has room there, and on its bench if not.
- **A player who has played this week** moves the trade to next week, because which team
  his points this week go to is not known here.
- **Value** is each player's value above a replacement player, from `sportstools values`:
  what he is worth to any team in the league, whatever its roster. The points above are
  what the players are worth to these two teams, which is why the two can differ. In a
  [guillotine league](#guillotine-leagues) a value counts your team's chance to still be in
  each week, as `values` does, so it is what he is worth to your team, and the notes say so.
- **In a dynasty league** the trade also counts what the players and any rookie picks are
  worth after this season: those got and picked up, less those given and dropped. The values
  gain `Later`
  and `Total` columns. A trade that does not clearly add points this season is worth
  making when it adds at least 60 points this season and after it together. `--seasons N`
  counts at most N seasons after this one.
- **Between seasons** a dynasty league's trade counts only
  [the seasons to come](#between-seasons), and is worth making when it adds at least 60 points
  over them. No lineup is looked at. A team over its roster limit drops the player worth least,
  never one with no value here, such as a rookie picked up as a free agent, and a spot the trade
  frees counts for nothing. Without `--league` it looks for a league with something to count.
- **Left out.** Rookie picks count only in a dynasty league, and waiver budget that changes
  hands is not counted. Sleeper's documented API lists no proposed trades, so the trade is the
  one you name.

### Naming a rookie pick

In a dynasty league `--give` and `--get` take [rookie picks](#rookie-picks-in-a-dynasty-league)
beside players or on their own:

```bash
uv run sportstools trade --give "Rush Carrier" --give "2027 1st from Rival" --get "Wire Wonder"
uv run sportstools trade --give "2028 2nd" --get "2027 1st from Team 3"
uv run sportstools trade --give "2027 1.03" --get "Wire Wonder"
```

| Typed | The pick |
|-------|----------|
| `2027 1st`, `2027 1st round` or `2027 round 1` | The team's pick in round 1 of the 2027 draft: its own, where it still has it |
| `2027 1st from Rival Manager` | The one that began with that team, by its name or a part of it: needed for one from another team where the team holds more than one of the round |
| `2027 1.03` | The 3rd pick of round 1 |

- **Whatever begins with a year and a space is read as a pick**, or refused as one. No player's
  name or Sleeper id does.
- **A pick has to be held** by the team that gives it. One that is not, or a name that fits two
  picks, is refused with the picks there are. The picks you get say which team the trade is
  with, as players do, and all of what you get must be on one team.
- **A pick to get with no player beside it** is looked for on every other team, where
  `2027 1st` fits each 2027 first they have, so give its team too: `2027 1st from Team 3`.
- **`2027 1.03`** also says where you expect a pick to fall. Until the draft's order is set it
  names the team's pick in round 1, counted as the 3rd pick of the round and not as the round's
  average, and is shown as `2027 1st (as 1.03)`. Once the order is set it names the pick with
  that place and no other.
- **A pick counts only after this season.** It joins no lineup, takes no roster spot and is
  never the drop. So a team that gives a player and gets only picks is left with a spot, filled
  as in any other trade.
- **With `--seasons N`** a pick is refused: what is known is what a rookie is worth over his
  whole career, not over N seasons. In a league that is not a dynasty league it is refused too,
  because its players do not carry over.

Under the values, a line says how far each round's average may be from what the pick turns out
to be:

```
  Value above a replacement player                    Value    Later    Total
    Give   Rush Carrier (RB, DAL)                     +14.9   +181.0   +195.9
    Give   2027 1st from Rival Manager                    -   +126.0   +126.0
    Get    Wire Wonder (WR, DET)                      +26.7   +993.8  +1020.4
    In all you give +321.9 and get +1020.4, a difference of +698.5.
    A round 1 pick counts the average over its round, from +99.6 to +152.4 by where it falls.
```

The [web app](#web-app)'s league page has a Trade tab that looks at a trade the same way,
with the players and picks chosen from both teams.

The output holds your real league data, so it should not be committed or posted anywhere.

## Draft assistant

`sportstools draft` follows each of your leagues' drafts that are not over, snake and linear,
full drafts and a dynasty league's rookie drafts alike. For each it shows how many picks have
been made, who is on the clock, your next pick and how many picks away it is, your picks so
far, the latest picks, and the best players still there. Before the season begins they are
ranked by [a forecast of it](#the-forecast-before-a-season), rookies included, and after that by
the league's values as `sportstools values` gives them.

```bash
uv run sportstools draft                 # each draft as it stands now
uv run sportstools draft --top 25        # list 25 of the players still there (default: 15)
uv run sportstools draft --watch         # read each draft again every 30 seconds until it ends
```

- **The order.** Each pick begins with the roster of its column on Sleeper's draft board, and
  goes to another roster when the draft's traded picks say so. In a snake draft the even rounds
  go back the other way. A pick Sleeper already lists, a keeper's included, counts as made, and
  a draft with a pick made counts as under way, or paused where Sleeper says so.
  Sleeper does not document a third-round reversal, and the order does not read one.
- **Who is listed.** Every player not on a roster and not picked yet. In a redraft league and a
  dynasty startup that is everyone. In a dynasty league's yearly draft it is the rookies with
  the veterans nobody kept. Where Sleeper says that a draft is limited, such as to rookies, the
  board says so, and the list may hold players your draft room does not have. Before the season
  the list leaves out players who have most likely stopped playing, since Sleeper does not say
  who has: one with no NFL team who did not play last season, and one who came into the NFL three
  or more seasons ago, has not played in the last three and is on no depth chart.
- **The values, once the season has begun.** The same figures as `sportstools values`. A rookie
  who has yet to play has none until he does, so he is counted and not ranked.
- **Adds.** What your best lineup gains with a player over the weeks the values count, from the
  players you have already: your roster and your picks in this draft. A slot nobody of yours
  can fill counts as one a replacement player fills, so the first player at a position adds his
  whole value, and one who would only sit on your bench adds nothing. Bench players count
  nothing as cover.
- **`--watch`** prints a draft again each time a pick is made or traded, or its status
  changes, and stops once every draft it follows is over, or when you press Ctrl+C. A failed
  read is tried again at the next look.
- **In the web app** the [Draft page](#web-app) shows the same for every league, and reads each
  draft again as `--watch` does for as long as it is on your screen.

Left out so far:

- Rookie kickers and defenders, whom the forecast does not cover: they are only counted.
- Auction drafts, and any other whose picks go in no set order, which are named and not
  followed.
- A guess at who will still be there at your next pick: the tool has no figures on where
  players are taken.

The output holds your real league data, so it should not be committed or posted anywhere.

### The forecast before a season

`sportstools values` goes by a player's last games, which says nothing of a rookie and little of
a player who missed the season. So until the first game of the season drafted for kicks off, the
draft board ranks players by a forecast of its own. With made-up players, in a dynasty league of
two teams, months before the season:

```
  Forecast for 2027, weeks 1 to 17, and the 5 seasons after it, with 2 teams.

      Best still there                                   Points   Value    Later    Total    Adds
   1. Sore Catcher (WR, BUF) [Out]                        231.3  +225.1     +4.3   +229.4  +170.6
   2. New Face (WR, KC) [rookie, NFL pick 5]              196.5  +190.2     +7.5   +197.7  +135.7
```

- **A player who has played** goes by his points a game over the last three seasons, the latest
  counting most, by the share of the games he played, by his age past 27, by whether his team is
  new, and at quarterback, running back and tight end by his place on Sleeper's depth chart.
- **A rookie** goes by the pick he was taken with in the NFL draft, and the same chart. The pick
  is shown beside his name. One the table of picks does not have yet is marked, and counts as
  undrafted until it does.
- **Kickers, defences and individual defenders** go by the projections, as in `values`, which
  hold each kicker near the average one. A kicker or a defence past the ones your league starts
  is listed after everyone else.
- **Your league** goes in with its scoring, its starting slots and its number of teams: `Points`
  covers the weeks it plays, and `Value` is what that is over the replacement player.
- **A redraft league** counts this season alone. **A dynasty league**, in its startup and its
  yearly draft alike, adds `Later`: what the player is expected to add over the replacement
  player in the five seasons after this one, or in fewer with `--seasons`. This season then counts
  nothing, not less, for a player who would not start in it. Rookies and veterans stand on the
  same scale, in the order of `Total`, and those under 5 points in all are listed by this season's
  points over the replacement player. A kicker's and an individual defender's `Later` is worked
  out as `values` does it, and a team defence has none. Where a league starts more players at a
  position than the later seasons were fitted for (32 quarterbacks, 48 running backs, 60 receivers
  or 24 tight ends), the board says not to rely on `Later` there.
- **An injury** is shown beside a player, but not how long he will be out, so look into it
  yourself. In the last 21 days before the season's first game, a quarterback, running back,
  receiver or tight end who is ruled out keeps part of what he would be forecast for this season
  if he were fit: 54% when he is out, doubtful or suspended, and 29% on a reserve list such as
  `IR` or `PUP`. Those are the shares that such players who were forecast to score 4 or more
  points a game went on to score, from 2010 to 2025 and, for those on reserve, from 2021. Before
  the 21 days he keeps all of it. A hurt kicker or individual defender always does, as this was
  not measured for them.
- **`Later` counts a hurt player** as if he were fit, but for a quarterback, running back, receiver
  or tight end on a reserve list in those 21 days who would be forecast under 10 points a game if
  he were fit: under 6 it counts nothing, and between the two a part. Both limits are at half a
  point a catch, so in your league's points they are higher for a player it pays more and lower for
  one it pays less.
- **The depth chart of a hurt quarterback, running back or tight end.** Sleeper moves a player who
  is ruled out to the back of his team's chart. He is forecast as if he were fit: moved up it past
  the team-mates he is forecast to outscore, as far as the first he is not. So a starter with a
  team-mate forecast to score more can drop behind him when he is ruled out, and a backup forecast
  to score more than the starter can rise. In the last 21 days his team-mates go by the chart as
  it stands, so those behind him score more this season. Before that, and in `Later` at any time,
  they go by the chart with him moved up. The chart is not used for receivers, so nobody gains by
  a hurt one.

`values`, `trade` and the web app's Values and Trades still go by last season's games until the
new one begins, so their figures differ from the board's.

A script fits the forecast, and checks it by forecasting each season from 2014 to 2025 with rows
fitted on the seasons before it alone. It reads the rosters and depth charts of the season's
opening week, which a draft held in the summer does not have yet:

```bash
uv run python scripts/draft_forecast.py
```

Averaged over the four positions, its order agreed with the season better than the order of last
season's points a game did, in all 12 seasons (a rank correlation of 0.56 against 0.39, and 0.58
against 0.45 without the rookies). In a 12-team redraft league the first 60 names added 122
points more in all, with a standard error of 47, and the first 120 added 171 more, with one of
35. It is still a forecast: players said to score 8 to 12 points a game were out by 3.5 on
average, and rookies taken in the first 12 picks by 4.2, so read close values as even. In the
drafts of 2014 to 2020 `Later` ran too high for the players it put highest: by about 40% for
quarterbacks, by 5% to 20% for running backs and receivers, and by up to 40% for the few tight
ends. Receivers taken in the first 12 NFL picks were said to add about 60% more than they did, or
worse.
The forecast has not been compared with where others draft players. ROADMAP.md's "Player values"
has the rest. The script takes less than a minute once the statistics are cached, and prints only
totals.

## Review

`sportstools review` looks back at your own decisions: the lineups you set, with
`review draft` the picks your team made in [the draft](#the-draft), with `review trades`
what each side of [your trades](#trades) got afterwards, and with `review waivers` what
the players you [picked up and dropped](#waiver-moves) did next, and what the waiver claims
in each league went for.

For every finished week of the season it sets your lineup beside two others made from the
same players: the best lineup there was, picked with the results in hand, and the lineup
`start-sit` would have picked before the games. With made-up players, and some rows left
out:

```
Review of the lineups you set in weeks 1 to 14 of 2026
Projections: the usage model, built from snaps, targets, carries, the matchup and team totals.

Synthetic League (2026): Synthetic Squad
  3 weeks reviewed, from week 5 to week 14.
  Your lineups scored 193.58 points. The best lineup there was each week comes to 212.18, so 18.60 points stayed on your bench, 6.20 a week: you got 91% of what was there.
  The tool's lineups would have scored 196.08, which is 2.50 more than yours, 0.83 a week, and 92% of what was there. That difference is made of:
    -3.50 from 2 calls between two players who both played. The tool's pick outscored yours 1 time, and yours outscored its pick 1 time. It stated 69% on average for its picks.
    +6.00 from replacing 1 starter of yours who did not play. The replay only knows that afterwards, where the tool sits a player once Sleeper lists him as out.
  Record: 1-1 as played. With the tool's lineups against the same opponents' scores: 2-0. With the best lineups: 2-0.

  Week     Yours      Best  On bench      Tool  Tool - yours  Result
     5     59.00     71.60     12.60     67.50         +8.50  Lost 59.00 to 60.00
    13     67.42     67.42      0.00     67.42         +0.00  Won 67.42 to 50.00

  Week 5
    The tool would have started
      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It stated 55%.
    The best lineup started
      Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10
      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50
  Week 13: you set the best lineup there was, and the tool would have set the same one.
```

`--week 13` reviews that week alone, `--season 2025` another season, and `--source baseline`
picks the tool's lineups with the [baseline](#the-usage-model-and-the-baseline) in place of
the usage model.
`--html reports/review.html` also writes the review as one HTML page, laid out as the web
app's Review page: a section for each league, with its table, and a card for each week.
`review draft`, `review trades` and `review waivers` take `--html` too, and their pages
have a card for each draft, trade or move. Like the start/sit page, a review's page loads
nothing from the internet and holds your real league data, so keep it under `reports/`.

- **Two different questions.** The best lineup is hindsight. It shows what was on your
  bench, and nobody sets it every week, the tool included. The tool's lineup is the
  decision: what `start-sit` would have told you, from your lineup and bench as they
  were, with the week projected from only the results before it. The gap between your
  lineups and the tool's is the part of the bench points that could have been known.
- **Points** are Sleeper's own, under the league's rules. Results keep two decimal
  places here, where the projections in the other reports are estimates and get one.
- **Calls.** Where you and the tool started different players and both played, the points
  they scored settle the call. The line counts how often each of you was ahead, and
  gives the probability the tool stated for its picks and how many of those calls it
  rated a coin flip. One season is a few dozen calls at most, which is too few to judge
  the percentages by. The [backtest](#backtest) checks them on thousands.
- **Starters on a bye** are counted on a line of their own. The schedule says so before
  the week and the tool never starts a player on a bye, so those points could have been
  known in full.
- **Starters who did not play** are counted apart as well. The replay sits a starter
  whose team played, who has no statistics for the week and to whom Sleeper gave no
  points, and starts the next player, as the tool does once Sleeper lists a player as out.
  It only knows afterwards that he did not play, so treat that line as what a check of your
  lineup before kickoff could have saved at most.
- **A week whose statistics are not all in.** nflverse publishes a game's statistics some
  hours after it, so a week can be over before they are. The week is graded once both
  teams of each of its games have statistics, and until then the review says which game it
  waits for. Each command looks again, and the web app does when a page is opened, at most
  every five minutes, though the download kept can hold them back by up to a day. Three days
  after a game's kickoff the week is graded without it, and the review names the game:
  points worked out from its statistics leave it out, and its players are never said not to
  have played. The draft, trade and waiver reviews and the [backtest](#backtest) wait the
  same way.
- **Record.** Your results in the weeks with an opponent, and what they would have been
  with the tool's lineups and with the best lineups against the same opponents' scores.
- **Which weeks.** Every finished week in which your team had players, up to the league's
  last week: the last week of its playoffs, or week 17 where its settings don't say when they
  end, as in a league without playoffs, or in a [guillotine league](#guillotine-leagues) the
  week its settings give its last two teams. So week 18 is never reviewed in a league whose
  playoffs end before it, nor any week after the last of one whose playoffs end in week 16 or
  earlier, even when Sleeper still lists a lineup for it. A week of the league's playoffs in
  which you had no game is left out. So is every week after your team was eliminated, in a
  league that drops a team each week, and so is a best-ball league, where Sleeper picks the
  lineup. The review is headed with the weeks that count in at least one of your leagues.
  `--week` with a week after a league's last says so for that league, and with one after
  every league's last, that there is nothing to review. The web app's Review page lists a
  league's weeks only up to its last.
- **A league that ended early.** Every league of a season that is over is listed as complete,
  so the status does not say in which week a league ended. In a league Sleeper lists as
  complete, the reviews read its matchups for its weeks up to the last its settings give.
  Sleeper's documentation does not say what they show once a league is over. In the leagues
  that cut a team each week seen so far, Sleeper showed a team without players from the week
  after it was cut, and once the league was over showed players again for many of those teams
  in some of the weeks after it. So the league is taken to have ended in the week before the
  first week in which one team or none is left that Sleeper has not shown without players
  since a week with them, or in which a team shown without players has them again while
  fewer teams are left than are out. A team shown without players and then with them again
  while at least as many teams are left as are out, as when a roster is emptied and filled
  again, is back in. Where the matchups show neither, the league's last week is the one its
  settings give. In a league of 14 that cuts a team each week, that is week 13, and no week
  after it is reviewed or graded.
- **The draft, trades and waiver moves** are graded the same way: each league on its own
  weeks up to its last, and no trade, move or claim Sleeper lists under a later week is read.
  The waiver review also leaves out a claim or move settled once the league's last game had
  kicked off, whatever week Sleeper lists it under, as [Waiver moves](#waiver-moves) says.
  Where a league's last week comes before the last week another league counts, its part says
  so, such as "This league's last week was week 15, so nothing after it is graded here."

What it cannot tell you: Sleeper's past weeks do not say who was on the reserve or taxi
list, so every player who was not starting counts as bench, and the best lineup can hold a
player you could not have started without a roster move. Positions are the ones Sleeper
lists now. The replay uses each game's betting line as it stood near kickoff. The usage
model reads each week's injury report as it stood before kickoff to hand on an absent
player's chances, but a starter is only sat when he turned out not to play.

The output holds your real league data, like the other reports, so it should not be
committed or posted anywhere.

### The draft

`sportstools review draft` grades the picks your team made in each league's draft on what
the players have scored since. With made-up players, and some rows left out:

```
Review of your teams' picks in the 2026 drafts
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  A snake draft of 5 rounds and 2 teams.
  Your team made 5 picks. The 3 with a going rate have scored 420.00 points where the going rate comes to 718.09, so they are 298.09 behind it. That is 2nd of the 2 teams.
  0 beat the going rate and 3 fell short of it. The best against it was Wade Receiver in round 1 (-4.67), and the worst Last Man in round 5 (-221.67).
  With the results in hand, 2 of your 5 graded picks were the best left at their position, and a player of the same position still on the board outscored the other 3.
  On draft day your picks' places were worth 130.70, and the players are worth 112.33 today: -18.37. The one that fell most was Flex Option (-16.25).

  Pick   Player                               Points  Games  Going rate  Against it  Best still on the board at his position
  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67  Sore Catcher 336.00, picked 1.02, and 1 other scored more too
  3.01   Rush Carrier (RB)                     70.00     14                          Spare Back 126.00, picked 4.01
  4.02   Sam Signal (QB)                      207.20     14                          nobody scored more

  Draft day against today
  Today is what the player is worth over a replacement player for the rest of this season, by the tool's values. Draft day is what the pick's place at the position is worth today: the third running back taken is set against today's third most valuable running back.
  Pick   Player                               Draft day           Today    Change
  1.01   Wade Receiver (WR)                       42.04           42.04     +0.00
  2.02   Flex Option (WR)                         26.65           10.40    -16.25
  3.01   Rush Carrier (RB)                        17.01           14.89     -2.12
```

- **Points** are worked out from nflverse's statistics for the finished weeks, under the
  league's own rules. Sleeper's own points only cover the players a team had, and a
  draft is graded against players nobody picked as well, so the figures can differ a
  little from Sleeper's.
- **The going rate** of a pick is the average scored by the players of the same position
  picked nearest to it: up to three before it and three after. It says what the league
  got for that position at that point in the draft, so a pick ahead of it did better
  than the going price and a pick behind it did worse. A position needs at least three
  picks in the draft to have one. The first players picked at a position have nobody
  before them, which flatters them a little.
- **Your place** is among the teams that drafted, by the points their picks are ahead of
  or behind their going rates. A pick counts for the team it was made for, whoever
  entered it: you, a co-owner, the commissioner or the manager before you.
- **Traded picks** count for the team that made them. A pick your team made with a pick
  it traded for is in your table, marked `*`, and counts towards your figures. A pick of
  your own that you traded away is listed under your table with the player the other
  team took, graded the same way, so you can see what you gave up. Sleeper leaves a
  traded pick in its first owner's column of the draft board, which is how the review
  tells. What the pick was traded for is in `review trades`.
- **Best still on the board** is hindsight: the player of the same position who was
  picked later, or not drafted at all, and has scored the most, if he has scored more
  than your pick. A player taken in another of the league's drafts, such as a draft for
  veterans held apart from the one for rookies, was not on the board.
- **Both measures are results.** An injury counts against a pick as much as a bad choice
  does, and nobody knew either on draft day. The tool gave no advice on the draft, so
  there is no pick of its own to compare, as there is for a lineup.
- **Which drafts.** Every finished snake or linear draft Sleeper lists for the league.
  An auction is named and not graded. A keeper is shown and not graded, because he was
  not picked from the board. A team defence counts its team's games, and an individual
  defender his own, those in which he did nothing that scores included.
- **Which weeks.** Every finished week of the season up to the league's last, as for the
  lineups. A draft that ended after the season had begun is graded on the weeks that kicked
  off after it only, and says so.
- **Draft day against today.** Each pick is also set against what its place in the draft
  was worth, both by the tool's [values](#player-values) as they stand today. Today is the
  player's value over a replacement player for the rest of this season, and in a dynasty
  league for the seasons after it too. Draft day, in a dynasty league's rookie draft, is
  the pick's worth as a [rookie pick](#what-a-rookie-pick-is-worth) by its number: what the rookies taken
  there went on to add. In any other draft it is what the pick's place at its position is
  worth today: the third running back taken is set against today's third most valuable
  running back, so a pick whose player is worth more than that rose and one worth less
  fell. A keeper has no place and is left out of the players the places are set against,
  since he was never on the board. In a dynasty league whose rosters carried over into a
  draft of more than ten rounds, so is every player already on a team as it began: the
  previous season's rosters, changed by the adds and drops made before the draft, and the
  players any of the league's drafts that ended earlier took, such as a rookie draft held
  before a draft for veterans and not dropped since. A player with no value today, such as one with no
  projection, is shown without one. The pick's line adds up the picks with both, and names
  the one that rose most and the one that fell most. Only the season under way has a worth
  today, or, until the next one begins, the season just over: a review of any other season
  says so. Reading it takes the week's projections, as `values` does.
- **Keeper and dynasty leagues.** A pick there can be worth more than this season, which
  is all the points and going rates count; draft day against today counts the seasons
  after it in a dynasty league. Where rosters carry over, the players already on them were
  not there to pick and Sleeper does not say who they were, so only the players picked
  later and that year's undrafted rookies count as still on the board.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

### Trades

`sportstools review trades` grades each trade your team made on what followed it. With
made-up players, and some rows left out:

```
Review of your teams' trades in 2026
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  Your team made 2 trades. The players you got scored 54.00 points in your lineup, and the players you gave up 44.00 in the lineups of the teams that got them: +10.00 to you. By that measure you came out ahead in 1 and behind in 1.
  Worth today, what your trades got you comes to 37.05 and what they gave up comes to 19.25: +17.80 to you. By that measure you came out ahead in 1 and behind in 1.
  Worth today is a player's value over a replacement player for the rest of this season, by the tool's values.

  Week 10 trade with Rival Manager, graded on weeks 11 to 14.
    You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in theirs from the players you gave up: +14.00 to you.
    Since the trade, wherever they played, the players you got scored 42.00 and the ones you gave up or released 40.00.
    Worth today, what you got comes to 10.40 and what you gave up or released comes to 19.25: -8.85 against you. 2 players or picks in it have no value today.
      Player                              In the lineup  Weeks started  Since the trade     Worth today
    You got
      Flex Option (WR)                            30.00         3 of 4            42.00           10.40
    You gave up
      Tad Ender (TE)                              16.00         2 of 4            40.00           19.25
    To make room you released Hurt Runner (RB), who scored 0.00 since.
    You also got Rival Manager's 2027 round 2 pick (no value today).
    You sent $10 of waiver budget to Rival Manager.
```

- **In the lineup** is what a player scored in the lineup of the team that got him, in
  the weeks after the trade, as Sleeper recorded it. Points on the bench, or after he was
  traded on or dropped, gave that team nothing. The verdict on each trade, and the count
  of trades you came out ahead in, use this measure.
- **Since the trade** is what a player scored in those weeks wherever he played, worked
  out from nflverse's statistics under the league's rules. It is hindsight: what a team
  would have had if he had stayed. A player released to make room for the trade counts
  among what you gave up here, because you lost him too.
- **Which weeks.** A week counts when its first game kicked off after the trade went
  through, up to the league's last week, as for the lineups. A week of the league's playoffs
  without a game, and the weeks after a team was eliminated, count for nobody. Once your own
  team is out of the league, nothing later counts on any measure, and the review says so.
- **When a player stops counting.** A player stops counting for the team that got him from
  the first week whose first game kicked off after it dropped him or traded him away, by
  nflverse's schedule, whatever week Sleeper lists that move under. A player dropped on the
  Tuesday after a week's games keeps that week, and one dropped after the league's last game
  keeps its last week. If the team gets him back, the weeks after it let him go do not count
  for the trade: each week counts for one of the moves that got him, and no week counts twice.
  Sleeper's documentation does not say under which week it lists a move. This rests on how
  it was seen to list them: many moves made after a week's games are listed under that week,
  whose matchups still show the player on the roster.
- **A move or a week with no time.** Sleeper's answers seen so far give every move a time. A
  move without one is placed just before the first game of the week Sleeper lists it under:
  among the other moves, and for the week a player it got counts from. A drop or trade away
  without one also keeps that week for the team wherever the week's matchups still list the
  player on its roster, since then it went through after the week's games. Where Sleeper
  lists a move that lets a player go and one that gets him under the same week, and one of
  them has no time, which came first cannot be told from the times. He was let go first if
  the team had him then, and got first if it did not. Once the team has let him go, it has
  him again only after a move that gets him back. Before that it may have had him from
  before, such as from the draft, and Sleeper's matchups decide: it had him if they list him
  on its roster in an earlier week, or in a later week before his next move counts, since a
  team that drops a player and gets him back has him on both sides. Where no such week was
  read, the two are read in the order they are placed in. Where neither has a time, that
  week counts for the move that got him. Where the schedule gives a week's games no time, so
  that the week may have kicked off before a move or after it, the week Sleeper lists the
  move under decides among the weeks that can be the first after it, for the week a player
  starts counting as for the week he stops.
- **Weeks started** is out of the weeks he was on the active roster, as Sleeper lists it
  for each week. That list leaves out the reserve and taxi lists, so a week a player spent
  on IR counts as a week he was not on the roster.
- **Picks.** A pick of this season's draft is followed to the player taken with it, and
  he counts from the later of the trade and the draft. Any other pick has yet to bring any
  points, so it counts on neither measure. Waiver budget that changed hands is listed too.
- **Worth today** sets each side against the other by what it is worth now, by the tool's
  [values](#player-values): a player at his value over a replacement player for the rest
  of this season, and in a dynasty league for the seasons after it too, and a pick still to
  be used at its value as a [rookie pick](#what-a-rookie-pick-is-worth), the average over its round until
  its place is known, with the least and the most it can be. It counts what changed hands
  in the trade, wherever the players and picks are now. A player released to make room
  counts among what you gave up. A player or pick with no value today, such as a pick
  outside a dynasty league, is shown without one and counts for nothing. Only the season
  under way has a worth today, or, until the next one begins, the season just over.
- **Both measures are results.** An injury after a trade counts as much as a bad choice
  does. The [trade analyzer](#trade-analyzer) looks at a trade before it is made and keeps
  no record of its call, so the review has nothing of its own to compare.
- **What is read.** Sleeper's transactions, week by week from week 1 to the last
  finished week; only your team's completed trades are kept. A team defence counts its
  team's games, and an individual defender his own, those in which he did nothing that
  scores included.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

### Waiver moves

`sportstools review waivers` grades each waiver claim and free-agent move your team made
on what the players did next, and lists the claims that failed. In a league with a waiver
budget it also shows what every team's claims went for, so you can see how the league bids.
With made-up players, and some rows left out:

```
Review of your teams' waiver claims and free-agent moves in 2026
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  Your team made 2 moves that went through, picking up 2 players and dropping 1, for $15 of waiver budget. 1 claim failed.
  The players you picked up scored 86.00 points in your lineup. Since the moves, wherever they played, the players you picked up scored 123.00 and the players you dropped 0.00: +123.00 to you.
  With the results in hand, 1 of your 2 graded pickups was the best free agent at his position, and a free agent of the same position outscored the other 1.

  What the waiver claims in the league went for
    2 waiver claims went through in the league, 1 of them yours. The median winning bid was $25, and the highest $35.
    Sleeper lists another team's bid for the same player on 1 of them, and the gap between the winning bid and the next was $5.
      Player             Week  Winning bid  Who won him, and the next bid
      Sore Catcher (WR)     9          $35  Rival Manager, over $30 by you
      Deep Reserve (TE)     3          $15  you, with no other bid listed

  Week 6 free-agent move, graded on weeks 6 to 14.
      Pickup                              In the lineup  Weeks started  Since the move  Best free agent at his position since
      Spare Back (RB)                             72.00         8 of 9           81.00  Hot Hand 126.00

  Week 9 waiver claim for $30 that failed. Rival Manager's claim for $35 took him.
    Sore Catcher (WR) scored 144.00 since.
    You would have dropped Flex Option (WR), who scored 63.00 since.
```

- **In the lineup** is what a pickup scored in your lineup in the weeks after the move, as
  Sleeper recorded it. Points on the bench, or after he was dropped or traded, gave your
  team nothing.
- **Since the move** is what a player scored in those weeks wherever he played, from
  nflverse's statistics under the league's rules, for the pickups and for the players
  dropped. It is hindsight: what you would have had if either had been started every
  week. A pickup into an open spot drops nobody, so he counts in full.
- **Weeks started** is out of the weeks he was on your active roster, as Sleeper lists it
  for each week. That list leaves out the reserve and taxi lists, so a pickup you put
  straight on IR shows no week on the roster.
- **Best free agent** is the player of the same position who was on nobody's roster when
  you made the move and went on to score the most, if he scored more than your pickup. Who
  was free is read from the league's waiver claims, free-agent moves, trades and cuts,
  whatever week Sleeper lists them under, and from the rosters Sleeper shows for each week. A
  player those moves named before yours stands where the last of them left him: on a roster
  if it added him or traded him, and free if it dropped him, released him in a trade or let
  him go in a cut. Anyone else is read from the first thing seen of him after your move, from
  the rosters of the first week whose first game kicked off after it: a claim or free-agent
  move that added him found him free, and a move that dropped him, a trade or a cut that
  named him, or a week's rosters listing him found him on a roster. Seen nowhere, he was
  free. The rosters Sleeper shows for a week are the ones it was played with: they show
  nearly every move made before its first game, most of those made during its games, and
  almost none made once its last game had kicked off. Where Sleeper shows no rosters for that
  first week, those of the week your move is listed under are read. A waiver claim is set
  against the players free going into its run, the claims Sleeper settled with it, whatever
  week it lists each of them under: a player another team won in the run was free, one
  another team dropped in it was not, and one you claimed in it is not set against your other
  claims. A move Sleeper gives no time is placed just before the first game of the week it is
  listed under, so it comes after a move made before that game and before one made after it.
  A player another team had on IR or its taxi squad is not on the rosters Sleeper shows, so
  he counts as rostered from the move that got him, or when a later week lists him, or a
  later move drops him, before any move adds him. A cut, in a league that cuts a team each
  week, was seen to drop the cut team's whole roster a few hours after the week's last game
  kicked off, in a transaction Sleeper's documentation does not describe. This rests on what
  Sleeper's rosters and transactions were seen to show, since its documentation does not say.
  Hindsight again.
- **Failed claims** are listed with the bid, the claim that took the player where another
  did and whose it was, Sleeper's note on why, and what the player scored since.
- **What the claims went for** counts every waiver claim that went through in the league, in
  the weeks read, yours among them: the median winning bid, the highest, where the middle
  half lies and how many went for $0. It says how many had another team bidding for the same
  player and the median gap to that bid, and gives the median for each position with at
  least 5 claims. The table has the 15 dearest. A league without a waiver budget has no bids,
  so it has none of this.
- **The next bid** is the highest one Sleeper lists from another team for the same player,
  settled at the same time, that was no higher than the winning bid. On a claim of yours
  that went through, the review says what would have been enough: "The next bid was Rival
  Manager's $12, so $13 would have won him." That is hindsight, and a lower bid could also
  have changed which of your claims was settled first. When the next bid was the same as
  yours, Sleeper's own order decided, and its transactions do not give that, so nothing is
  said about what would have won him. A higher bid can fail too, for want of a roster spot or
  of budget: it is named apart, with what Sleeper says about it. Sleeper can list a bid under
  the week after the claim it lost to, so on the latest week read a next bid can be missing
  until the following week is over.
- **Which weeks.** A week counts when its first game kicked off after the move went
  through, up to the league's last week, as for the lineups. No week after the last is read.
  A claim or free-agent move that went through or failed once the last game of the league's
  last week had kicked off, by nflverse's schedule, is not among the league's claims or your
  moves, whatever week Sleeper lists it under: nothing it added could play in the league.
  It is still read for who was free, since what it added or dropped says where a player
  stood before it. Sleeper's documentation does not say under which week it lists a claim.
  This rests on how it was seen to list them, under the week they were made in, so that the
  run settled after a league's last game is listed in part under its last week. A claim or
  move Sleeper gives no time is kept, and so is every one when the schedule gives no time
  for the last week's games. A move made before the last game is kept too. One made once the
  last week's first game had kicked off, such as a pickup on the Sunday of a final that ends
  on Monday night, has no week left to be graded on, and once that week is over the review
  says "This league had no week left after it". A week of the playoffs without a game counts
  for nothing. Once your team is out of the league, as in a league that cuts a team each
  week, nothing later counts on any measure, and the review says from which week Sleeper
  shows your team without players.
- **When a pickup stops counting.** A pickup stops counting for your team from the first week
  whose first game kicked off after you dropped him or traded him away, whatever week Sleeper
  lists that move under, as in the [review of the trades](#trades). One dropped on the
  Tuesday after a week's games keeps that week, and one dropped after the league's last game
  keeps its last week. A player you picked up again counts for the second move only from the
  weeks after it, so each week counts for one of the moves and no week counts twice. This too
  rests on how Sleeper was seen to list moves, since its documentation does not say. A move
  Sleeper gives no time, or a week whose games it gives none, is read as in the review of the
  trades: such a move is placed just before the first game of the week it is listed under,
  and is graded from that week.
- **All three measures are results.** An injury after a pickup counts as much as a bad
  choice does. The tool's own waiver call for a past week is not replayed, so there is
  nothing of its own to compare. A team defence counts its team's games, and an individual
  defender his own, those in which he did nothing that scores included.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

## Promotions

`sportstools promos` values each promotion you hold at FanDuel or DraftKings and picks the
bet that makes the most of it. You enter your promotions in `promos.toml`, by hand or with
the web app's **Add a promotion** form (see "Web app" below):

```bash
cp promos.example.toml promos.toml    # then replace the examples with your own
uv run sportstools promos --list     # check the file; reads no prices and needs no key
uv run sportstools promos            # the best play for each promotion
uv run sportstools promos --cost     # what reading the prices would cost; reads none
```

`promos.toml` is ignored by git. `--file` reads another file, and `SPORTSTOOLS_PROMOS_FILE`
changes the default. Prices under 10 minutes old are reused; `--refresh` reads them again,
which costs credits.

The report and `promos --list` show each promotion's limits beside it. Its sport is among
them when it covers more than one, or one other than its kind's own: the NFL, or the NBA for
an Early Win. So a boost for college basketball alone says `sport: basketball_ncaab`.

A promotion is over once its `expires` has passed, or once its `kickoff_to` has, since
none of its games is left to bet on. `promos`, `promos --list` and the web app's
Promotions page take it out of the file as they read it, with the comment lines just above
it, and say which ones they took out. Every other line stays as you typed it. A file they
cannot cut up safely, such as one with its promotions written as inline tables, is left as
it is, and a promotion that is over is only left out of the report.

With made-up prices:

```
Promotions at Thu Dec 10, 4:00 PM EST

Sunday bonus bet: FanDuel bonus bet of $25.00
  Expires Sun Dec 20, 11:59 PM EST
  Best play:
    Dallas Cowboys moneyline +180 at FanDuel
      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST
      Fair chance 34.4% from 2 books. Price seen 6 h 0 min ago.
      Only 2 books price this line, so its fair chance is a rough estimate, and so is the value worked out from it.
    Stake: the whole $25.00 bonus bet
    Expected value: $15.47, which is 62% of its face value
  With a hedge, on the same bet:
    Hedge: $30.00 on Kansas City Chiefs moneyline -200 at DraftKings. Price seen 6 h 0 min ago.
    Locks in $15.00: $15.00 if the first bet wins, $15.00 if the hedge wins.
```

- **Kinds.** Bonus bets, profit boosts, no-sweat bets, deposit matches, bet-and-get offers,
  parlay boosts, parlay insurance, a boosted price on one named bet and Early Win.
  `promos.example.toml` shows the settings for each.
- **A parlay boost that grows with each leg**, such as 5% on two legs up to 105%, takes
  `boost_by_legs = { 2 = 5, 3 = 10, 4 = 20 }` in place of `boost` and `legs`, as the
  promotion's terms list it. The largest number of legs given counts for any parlay
  longer than it, and a promotion that gives both is refused. Each leg added raises the
  boost and lowers the chance that the parlay wins, so the tool finds the best parlay at
  each number of legs the schedule gives, recommends the one with the highest expected
  value, and says how many legs that is, the boost it earns and what each number of legs
  was worth. A longer parlay than the schedule's largest is not tried. Each leg comes from
  a sport already being read, so the search costs no more credits. `promos --list` and the
  web app's Promotions page show the schedule.
- **Parlay rules.** A parlay's `min_odds` and `max_odds` are the whole parlay's price, so
  "total bet odds must be +300 or longer" is `min_odds = 300`, and `min_leg_odds` holds
  each leg. `legs` is that many legs exactly; `min_legs = 3` in its place is "3 legs or
  more", and the tool tries 3, 4 and 5 legs and says what each was worth. `parlay_type =
  "same_game"` is a boost for a same-game parlay alone: no parlay across games is
  recommended, and the same-game parlays below are listed to look up. `"across_games"`
  excludes them, and `"any"`, the default, takes both. A profit boost for "a single,
  parlay or same-game parlay" takes `parlays = true`: the tool weighs the best single
  against the best parlay of 2 to 4 legs at the same boost, its odds limits are the whole
  bet's price, the single keeps its hedge, and it takes `parlay_type` too. `sgp_plus = true`
  says that a boost also takes SGP+ or SGPx (below). `promos --list`
  and the web app's Promotions page show each of these limits.
  ([#139](https://github.com/JustinGOrefice/SportsTools/issues/139))
- **Same-game parlays to look up.** The tool cannot see a book's own price for several
  legs from one game, so it does not pick one. For a parlay boost that gives a boost on
  two legs, it lists up to three games' best pair, from the prices it already reads:
  a side (moneyline or spread) with the total, a team's moneyline with a half-point
  spread from the same game, or, when the promotion's `markets` name player props beside
  the total or a side, a prop with its game's total or a side. For one that gives a boost
  on three legs, it lists up to three games' moneyline, half-point spread and total
  together, and with props, three to five legs of one game with a prop among them: see
  below. Each comes with its fair chance, what the legs' prices multiply to and the
  shortest price that is still worth taking with the boost. A parlay with a moneyline and
  a spread, and a prop whose link makes the pair likelier, also say where the app's price
  is likelier to be, since the book prices the link too. When nothing else fits the boost,
  as on a night with one game, the report says that only these do. Look them up in the
  app, and check the price it offers for one:

  ```bash
  uv run sportstools promos --promotion "Two-leg boost" --same-game 1 --price +250
  ```

  That says what the price is worth with the boost for that many legs and, when it is
  worth taking, prints the `bets add` command that logs it once you place it. Within ten
  minutes of the report it uses the prices the report read, at no cost, so it checks the
  parlay the report numbered, even for a promotion that names fewer markets than another.
  `--promotion` alone reports one promotion. The web app's Promotions page has a box
  under each parlay for the same check. For a side with the total, the fair chance is
  the two legs' chances multiplied: on nflverse's schedules for 1999 to 2025, a game's
  side and its total were measured as unlinked, and `scripts/same_game_link.py` measures
  it again ([#52](https://github.com/JustinGOrefice/SportsTools/issues/52)). For a
  moneyline with a spread, the final margin settles both: for one team the fair chance is
  the less likely leg's, and for the favourite's moneyline with the underdog's spread it
  is the chance the favourite wins by less than the points, the two chances added less 1.
  The underdog's moneyline with the favourite's spread never wins and is not listed, and
  neither is a spread on a whole number, where a push changes what the parlay pays.
  `scripts/same_game_sides.py` checks these chances on past games
  ([#128](https://github.com/JustinGOrefice/SportsTools/issues/128)). A spread or a total
  on a whole number is still listed beside the total or a side, and the list and the price
  check say that such a leg can push, which takes it out of the parlay and shortens its
  price. Three legs put the two together: the chance on the margin, from the moneyline and
  the spread, times the total's, since on 2006 to 2025 the margin and the total were again
  measured as unlinked, and `scripts/same_game_three_legs.py` measures it again
  ([#127](https://github.com/JustinGOrefice/SportsTools/issues/127)). `ROADMAP.md` has the
  figures. A book may refuse to combine a moneyline with a spread: the report names the
  parlays listed that do not have both from one game, or says to try the next where they all
  do. Four or five legs need a prop among them, and six or more are not
  listed. Only NFL, college basketball, college football and NBA games are listed, because
  the links between a same-game parlay's legs were measured only for those: see below for
  the college games and the NBA. A promotion for another sport, such as an NHL same-game
  boost, says so: a boost for same-game parlays alone says it in place of "none fits", and
  one that takes any parlay says it beside the parlay across games it recommends
  ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)).
- **SGP+ and SGPx.** FanDuel's SGP+ and DraftKings' SGPx put a same-game parlay and legs from
  other games in one bet. For a boost with `sgp_plus = true`, or with "It also takes SGP+ or
  SGPx" ticked on the Promotions page, the report lists up to three after the same-game
  parlays, numbered on from them, each built on another game's same-game parlay. Where all
  of those worth taking have a moneyline beside a spread from that game, which an app may
  refuse, the best without the two is listed as well if it is worth taking, in place of the
  last where there are three. It can be on a game already used. The same-game parlay is
  chanced as above for its sport.
  Each other leg comes from a game of its own, and since separate games are unlinked, the
  chances multiply. The bet has three to five legs, and its whole price is held to the
  promotion's odds limits. The same price check is for these too, and the form under it logs
  the bet with each leg on its game. The `bets add` command it prints names one sport and
  leaves the legs to be matched, with `bets leg` or on the Bets page, where a leg in another
  sport names its own. So the form is the shorter way for a bet with legs in more than one
  sport. Like any same-game parlay it gets no closing price.
  Every leg counts towards the number the promotion asks for, whichever game it is from. The
  books' rules that could be read do not say so, so check that the app shows the boost before
  you place one. It is worth most for a boost that takes no parlay across games, or on a day
  with few games: on made-up NBA prices, a 25% boost on 3 legs makes about $0.80 on average on
  a $10 stake this way and about $0.90 on a parlay across three games, where three legs of
  one game make less than either (below). Two same-game parlays in one bet are not listed,
  because the second gave away more to the book than it added.
  ([#223](https://github.com/JustinGOrefice/SportsTools/issues/223))
- **A boost on 3 legs or more outside the NFL.** Player props were measured only for the
  NFL, so in the NBA and the college sports three legs from one game are always its
  moneyline, its spread and its total. The moneyline and the spread count as two legs but
  pay about what one does, since the final margin settles both, so three legs pay about
  what two do. The report says so in place of "try the next", with what the best of them
  is worth at the price expected: on made-up prices of -110 a side, a 25% boost on three
  NBA legs makes about $0.50 on average on a $10 stake, and the same boost on two legs
  about $0.80. If the app refuses the moneyline beside the spread, the tool has no other
  parlay of one game for such a boost there. If the promotion takes SGP+ or SGPx, the list
  has one of those without the two whenever the tool finds one worth taking.
- **College basketball and college football.** Their same-game parlays are a game's
  moneyline, spread and total, two or three legs as above, with no player props: how a
  prop goes with its game was measured only for the NFL. `scripts/college_same_game.py`
  measured the rest on CollegeBasketballData's and CollegeFootballData's betting lines and
  final scores, each sport on its own, fitting on earlier seasons and checking on later
  ones. Those lines are of unknown timing: neither site says they are the closing lines,
  so the figures rest on lines that may have been taken before the close. In college
  basketball, on teamrankings' lines for 2013 to 2023 (45,439 games), no link between
  covering the spread and the total held up, fitted on earlier seasons and checked on later
  ones, so they are counted as unlinked. Still, on every season and every provider, a favourite
  giving more than 5 points and up to 15 covered or won with the over a little less often
  than that, and one giving more than 20 a little more often. There, as the owner decided
  on 2026-12-22, only the side with the total that lean makes likelier is listed, at the
  unlinked chance, so the tool may count it a little less likely than it is but never
  likelier: from 5 to 15 points the favourite's side with the under or the underdog's with
  the over, and past 20 the favourite's with the over or the underdog's with the under.
  The favourite winning by less than the points does not go with the total there: which
  way it leans turns on how winning and covering each go with the total, which were not
  measured closely enough to say, and the owner chose on 2026-12-22 to keep it out. Where
  it gives 10 to 15, the favourite winning with the over held up as less likely, a link of
  -0.07. The fair chance counts it for legs won where a team wins, not where a spread is
  covered: the favourite's moneyline with the under, or the underdog's with the over. In
  college football, on Bovada's lines for 2019 to 2025 between two FBS teams (4,539
  games), they are counted as unlinked where the favourite gives 21 points or fewer,
  though from more than 14 points to 21 it covered with the over a little more often on
  every season and every provider. There, in the same way, only the favourite's side with
  the over, or the underdog's with the under, is listed. Past 21 points, the favourite
  covering went with the over: fitted on 2019 to 2022 at +0.24, the link held up on 2023
  to 2025, and fitted again on every season it is +0.32, which the fair chance counts.
  There only the favourite's spread with the over, or the underdog's with the under, is
  listed, and a moneyline only as the favourite's, beside its spread with the over: an
  upset did not go with the total as the link says, and a game with a team from outside
  FBS, which the tool cannot tell apart from the others, was linked more strongly (+0.58).
  Each band of points takes in its top, as the measuring did: a favourite giving exactly
  5, 10, 14, 15, 20 or 21 points is in the band that ends there. In both sports a
  moneyline with the total is listed only for a game whose spread was read, which tells
  its band, so a promotion that names a moneyline and the total but no spread reads the
  spreads too, for a credit more. It reads them even where the Pennsylvania markets list
  leaves them out at its book, though none is then recommended, and the report says so.
  The favourite's moneyline with the underdog's spread wins when the favourite wins by less
  than the points. In college football, where the favourite gave 14 points or fewer, that
  happened in 190 of 1,235 games, where the legs' chances gave 227.9. So there it is counted
  at 83% of its chance, and listed only where that still makes it the best parlay of its
  game. The report says so beside it. Past 14 points it happened as often as the chances
  said, so it is counted whole, as in college basketball and the NFL, but there it goes
  with no total, since the bands lean. Bowl games and the basketball tournaments count
  like any other game. The report and the price check say
  where each sport was measured and credit that site, as their terms suggest. Data
  provided by CollegeFootballData.com and CollegeBasketballData.com. `ROADMAP.md` has the
  figures. To measure them again, set your own free key as `CFBD_API_KEY` in `.env`, which
  only the script reads, and fetch once:

  ```bash
  uv run python scripts/college_same_game.py --sport ncaab --fetch --env-file .env
  uv run python scripts/college_same_game.py --sport ncaaf --fetch --env-file .env
  uv run python scripts/college_same_game.py --sport ncaaf --teams other
  uv run python scripts/college_same_game.py --sport ncaaf --provider "ESPN Bet" --first 2023 --split 2024
  ```

  The free tier allows 1,000 calls a month for both sites together. The two fetches above
  take 69: 55 for basketball's 11 seasons, five slices each, and 14 for football's seven,
  regular season and postseason apart. The last two commands read only what those
  fetched. Before its first call a run asks the site how many calls are left, which costs
  none, and it stops when fewer than 450 are left or after 150 calls. Every answer is kept
  in the tool's cache, outside the repository, and a run without `--fetch` reads only the
  cache, for nothing, so a season not yet over is refused. Nothing fetched is ever
  committed, as the sites' terms require: only the figures fitted on it.
- **The NBA.** Its same-game parlays are a game's moneyline, spread and total too, two or
  three legs, with no player props. They were measured in a weaker way than the others':
  asked on 2026-12-23, and told that it is weaker than closing lines, the owner said yes to
  measuring them with the free data already approved. No source the tool may use has the
  NBA's past spreads and totals, so `scripts/nba_same_game.py` puts two figures in their
  place, which were Claude's choice. A
  game's spread is worked out from its closing win chance, and its total from the two
  teams' other games that season, never from the game's own score. On 5,896 regular-season
  games from 2021-22 to mid-March 2026, no link between a game's side and its total held
  up, fitted on earlier seasons and checked on later ones, so they are counted as
  unlinked. Still, over the five seasons together the favourite won with the over a little
  more often than that. So a moneyline goes with the total only as the favourite's with the
  over or the underdog's with the under. That follows the rule the owner chose on 2026-12-22
  for the college bands that lean, to list only the pairs the lean favours, and using it for
  the NBA was Claude's choice in building it. Covering a spread went the same way, by too
  little to tell from unlinked, and on 2026-12-23 the owner chose the same rule for a
  spread, alone or beside its moneyline. That lists fewer parlays, each likelier to be
  counted a little low than high. The favourite's moneyline with the underdog's spread is
  not listed, since it cannot be checked without past spreads.
  The same method was tried on the NFL and both college sports, whose lines are known: in
  every band of more than 1,000 games its link came within 0.04 of the one the lines give,
  and past 21 points in college football, where the link is strongest, the two matched. A
  link looks a little smaller this way than it is. Favourites giving more than 15 points
  were few, 150 games, and playoff games were not measured but are counted the same. The
  report and the price check say how the NBA was measured. The closing win chances are
  from Bet Better (betbetter.world),
  [10.17632/5mygfmbjsj.1](https://doi.org/10.17632/5mygfmbjsj.1),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), kept outside the repository,
  and `ROADMAP.md` has the figures. To measure it again, and to try the method on a sport
  whose lines are known:

  ```bash
  uv run python scripts/nba_same_game.py
  uv run python scripts/nba_same_game.py --earlier
  uv run python scripts/nba_same_game.py --sport nfl
  ```

  `--earlier` works out each total from the games before it alone. `--sport ncaab` and
  `--sport ncaaf` read what the college script fetched.
- **Props in a same-game parlay.** A player prop goes with its game: a quarterback's
  passing yards with the over, a running back's rushing yards with their team's side. On
  nflverse's player stats for 2006 to 2025, `scripts/prop_link.py` measured that link for
  passing yards, attempts, completions and touchdowns, rushing yards and attempts,
  receiving yards, receptions and an anytime touchdown, and the fair chance counts it
  ([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)). Where the link makes
  the pair likelier, the list ranks and filters pairs by where the app's price is likelier
  to be. To pair a prop, the tool needs the player's team and position, which it takes
  from Sleeper's player list, free and cached for a day. A player it cannot place on one
  of the game's two teams, or at a position the link was measured for, such as a
  receiver's rushing yards, is left unpaired; the report names any prop market that was
  not measured at all, and says so when the player list could not be read. A
  quarterback's rushing yards, rushing attempts and anytime touchdown were measured apart
  from a running back's, since a book posts them for quarterbacks who run and they go
  with the game differently. Two props
  from one game are paired too, where `scripts/prop_pair_link.py` measured how they go
  together on the same seasons: one player's two props, such as passing yards and
  touchdowns, two teammates', such as a quarterback's passing yards and a receiver's
  receiving yards, or two opponents'. Two lines of one player's market, and a pair with
  too few games to measure, are not paired. For a boost on three to five legs, or on a
  number of legs or more, it also lists parlays of three to five legs from one game with
  a prop among them: one side, or a moneyline with a spread, and one total at most, beside
  props, every pair of them measured. The fair chance counts every pair's link at once, and
  `scripts/prop_parlay_check.py` checked that on seasons the links were not fitted on.
  One team's moneyline and spread count as the less likely of the two, which wins only
  when the other does. The favourite's moneyline with the underdog's spread, a win by less
  than the points, is counted as unlinked from the props: `scripts/narrow_win_prop.py`
  found its links with them no better than none. `scripts/prop_link.py`,
  `scripts/prop_parlay_check.py` and `scripts/narrow_win_prop.py` ran while nflverse's
  schedules named the Rams, Chargers and Raiders by their old names, which put some of
  those teams' players on the wrong side of their games; `ROADMAP.md`, Phase 7, says what
  that moves.
  The tool grows them from the best parlays of a leg fewer, so a longer one is the best it
  found, not every one there is. Five legs take longer to work out, so they are ranked on
  a rougher chance first and the best three of each game are worked out in full. Six legs
  or more are not listed: each would take about sixteen times as long as five, and their
  chance was not checked. `ROADMAP.md` has the figures.
- **A boosted price** is the one kind that does not look for its bet. You name it: the
  game, the market by The Odds API's key, the side, the line and, for a prop, the player.
  The tool reads that one game, at a credit for each market named, and sets the boosted
  price against the fair chance from the books that price both sides of the line. A
  team's name fits every game it has to play, so the game is the first of them, and the
  promotion has to give the day of its game in `kickoff_to`, or its own `expires`: without
  one, the bet would pass to the team's next game once this one is over. When the game
  has kicked off, the report says so. Part of a name that fits two players, or both
  teams, is not guessed at: the report names the bets it fits. It
  also shows what the books pay for the same bet without the boost, and the hedge when
  your other book prices the other side.
- **Early Win**, which FanDuel and DraftKings both run, pays a moneyline as a win once its
  team leads by a margin at any point in the game, overtime included, or wins at the end.
  FanDuel's "10 up to win" is `kind = "early_win"` with `margin = 10`; DraftKings' margin
  may differ. It takes `max_stake` and the limits every kind takes, and it is valued for
  NBA moneylines alone, so the NBA is its sport unless another is named. The tool ranks
  each NBA moneyline it can price by expected value: the bet is paid as a win with the
  team's fair chance plus the chance it leads by the margin and still loses, which the
  report shows beside the play. That chance comes from a model fitted, by
  `scripts/early_win.py`, on 5,879 NBA regular-season games from 2021-22 to mid-March
  2026, for whole margins of 5 to 20 points; any other margin is refused. Playoff games
  were not measured, so a playoff moneyline is valued with the regular season's figure. Up
  by 10, it is about 15% for an even game, 17.5% for a team with a 20% chance and 7% for
  one with 80%. A team whose fair chance is under 6% or over 94% is left out. Beside a play
  on a team under 20%, with or without a hedge, the report says the figure may be a little
  high, and under 10% that only 87 team-games were measured there. The hedge is the other
  team's moneyline at your other book: when the team leads and loses, both are paid, so
  what the hedge locks in is the least it ends with, and the report says when the best play
  with a hedge loses money on average. A promotion for another sport says why it is not
  valued there, and its prices are not read; `promos --list` shows its sport. The
  play-by-play is from SportsDataverse's ESPN release (Data: SportsDataverse
  (sportsdataverse.org), CC BY 4.0) and the closing win chances from Bet Better
  (betbetter.world), [10.17632/5mygfmbjsj.1](https://doi.org/10.17632/5mygfmbjsj.1),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Neither is kept in the
  repository; `ROADMAP.md` has the figures and the check on seasons the fit did not see
  ([#189](https://github.com/JustinGOrefice/SportsTools/issues/189)).
- **A line with one side.** Books show a player's main line with an over and an under,
  and his other lines, such as "25 points or more", with the over alone. A margin cannot
  be taken out of one price. So a book that shows a boosted price's line that way counts
  by an estimate: the margin on the nearest line it prices in full, for the same player,
  is taken out of its one price. The report says how many of the books behind a fair
  chance were counted like that. It is a rougher figure than a full line gives: on real
  lines where the answer was known from other books it was about 2.8 points out on
  average, and a little high, against about 1 point between books that price both sides.
  A check on 20 games found it about 2.7 points out across 132 lines, no worse on lines 10
  to 20 points of chance from the book's line in full than on those nearer, and worse
  further out, so a line whose price is more than 20 points of chance from it gets no
  estimate from that book. `sportstools check-estimate` measures it again (see
  [Odds](#odds)). When no book
  prices any line for the player in full, or every such line is too far away, there is no
  fair chance, and the report says which and gives the chance at which the boosted price
  breaks even beside the chances the ordinary prices imply.
- **Fair chance** is the average, across up to ten books that show the same line, of each
  book's prices with its margin removed. **Expected value** is what the promotion is worth
  on average at that chance. Both are estimates.
- **Best play** has the highest expected value. **With a hedge** has the most profit that
  is locked in by betting the other side at your other book, and it can be a different
  bet; for an Early Win, whose hedge locks in about nothing, it has the highest expected
  value with the hedge. Parlays get no hedge.
- A bonus bet you would win from a promotion counts at 70% of its face value unless the
  promotion sets `bonus_bet_value`. `bets report` measures what your own bonus bets
  returned and were worth at the close ([Bet log](#bet-log)), to replace the 70% once
  enough are logged.
- **A bet-and-get whose reward is not a bonus bet**, such as a subscription, takes
  `reward`, what it is, and `reward_value`, what it is worth to you in dollars, in place of
  `bonus`. The figure is yours and is counted whole: a reward you would not have bought is
  worth less to you than its price. The report names the reward, says the figure is your
  own value for it, and says how much of what a hedge locks in is the reward and not cash.
  When the terms count the amount wagered and not one bet, `over_several_bets = true`
  lets the stake be spread over bets, valued as bets priced like the one shown, as a
  deposit match's wagering is.
- A play that fewer than four books price says so: its fair chance is a rough estimate,
  and so is the value worked out from it. That happens with a game more than a week
  away, which few books have priced. [Smart bets](#smart-bets) leave such a line out;
  here it is kept and marked.
- With [bankroll rules](#bankroll-rules) set, a stake or a hedge of your own money that
  is over them is marked with the rule that binds: the maximum stake, the budget or the
  loss limit. A hedge is checked with the first bet already placed, so the two together
  are held to the budget and the loss limit. Nothing is cut down, because a smaller hedge
  would not lock the profit in. The price check of a same-game parlay or an SGP+ marks its
  stake the same way. It still says whether the price is worth taking, which is about the
  price and not the stake.
  A bonus bet's stake is not your money, and a deposit match's wagering is spread over
  many bets, as a bet-and-get's is with `over_several_bets`, so none of them is held
  against a rule. A rules file or a bet log that cannot be
  read stops the command.
- **Dates and sports.** `expires` is when the bet has to be placed by, and says nothing
  about when its game is played. A promotion for the games of certain days takes
  `kickoff_from`, `kickoff_to` or both, as in `kickoff_to = 2026-12-12` for "any fight on
  December 11th and 12th", and games outside them are left out. `sport` is The Odds API's
  name for a sport, and a promotion that covers several takes a list, as in
  `sport = ["mma_mixed_martial_arts", "boxing_boxing"]`. A parlay can then take its legs
  from more than one of them. Each sport is read apart, so each costs a credit for each
  market: name the markets a promotion can use, as in `markets = ["h2h"]` for fights.
- **Futures**, a bet on who wins a competition such as the Super Bowl, can take a profit
  boost, a bonus bet or a no-sweat bet. The Odds API lists each competition as a sport of
  its own with one market, `outrights`, so the promotion names the competition as its
  `sport` and gives `markets = ["outrights"]`. `games`, if given, takes parts of the names
  of the outcomes it may be used on. `promos.example.toml` has an example.
  - The fair chance is the consensus of the books that price the competition's whole
    field: the outcomes that more than half of them price. A book that leaves part of the
    field out is not counted, since its margin cannot be taken out of a list it has cut.
  - The margin is taken out as for any other market, more of it from the longer prices,
    which matters more here than anywhere, because a field has many long prices. The
    report also gives the fair chance and the expected value with the same share taken
    from every price, so you can see how much the choice moves them. Nothing has been
    fitted to choose between the two for futures.
  - No hedge is worked out: one bet at your other book cannot cover every way a futures
    bet loses. The report says so.
  - The report says when the bet settles: once the competition is decided, no sooner than
    the start of the event that decides it. Until then the stake is held back under your
    [bankroll rules](#bankroll-rules).
  - A competition is read only once your [Pennsylvania markets list](#pennsylvania-markets-list)
    has `outrights` for it at the promotion's book. The list comes with the title futures
    of the NFL, college football, the NBA and college basketball.
    `sportstools futures` lists the competitions with futures for free, and
    `sportstools futures KEY` reads one, for a credit, and says which books price its
    whole field (see [Odds](#odds)).
- **A profit boost on player props.** A profit boost's `markets` can name player prop
  markets by The Odds API's keys, as in `markets = ["player_pass_yds",
  "player_pass_yds_alternate"]`, beside `h2h`, `spreads` and `totals`. The main markets are
  read for every game at once; each prop market is read one game at a time, for each game
  the promotion covers that has not kicked off, at a credit a market a game. So `games`,
  `kickoff_from` and `kickoff_to` keep the cost down. Every prop your book prices is valued
  under the boost against the fair chance across the market and its alternate lines, with
  each book counted once, by its line in full or else by an estimate (see the line with one
  side, above). The report says how many books price both sides of the play's line, and in
  how many of the games the props were priced. A prop market is read only where the
  Pennsylvania markets list has it at the promotion's book, so add it there first (see
  [Odds](#odds)). A parlay boost's `markets` can name player props the same way, read
  the same way; each prop is then a leg the parlay can use.
- **A profit boost on alternate lines.** Most boosts take any spread or total, alternate
  lines included. Name `alternate_spreads` and `alternate_totals` in `markets`, beside the
  main markets, or tick them on the web app's Promotions form. They are read like a player
  prop: one game at a time, at a credit a market a game, in the games `games` names, or
  else in every game still to kick off, up to `--max-credits`. Each line is valued with the
  main spread or total at the same number, at every book that shows it in either, each book
  once, so one book's main line counts for another book's alternate. A hedge is looked for
  at the other book among its main and alternate lines, at the longest price. A parlay
  boost's parlays across games can take an alternate line as a leg; its same-game parlays
  stay on each game's moneyline, main spread and main total. On a whole number, a line can
  push, which the report says beside the play: the expected value leaves the push out, and
  a hedged bet that pushes returns both stakes.
- **What a read costs.** `promos --cost` says what reading the prices would cost and stops:
  it lists the games, which is free, and reads no prices. `promos` reads no game one at a
  time when those reads, for player props, alternate lines and boosted prices, could cost
  more than `--max-credits` (20 by default); it says what they would cost instead. Two
  alternate markets on every game of a full NFL slate are past that: name the games, or
  raise the cap. Prices read in the
  last ten minutes are reused at no cost, so neither counts them, unless `--refresh` is
  given. Both `promos` and
  the web app's Promotions page say what credits a read used. The page reads nothing until
  you press its button, so until the list of games has been read it gives the cost of each
  game whose props are read beside the rest.
- Other kinds search only moneylines, spreads, totals and futures for a promotion's best
  play, each market a promotion needs costs one credit, and a promotion's own terms still
  decide what qualifies. Read them before you bet.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Every time is shown in Eastern time.

## Smart bets

`sportstools smart-bets` lists the FanDuel and DraftKings prices that pay more than the
fair price, largest edge first, with a stake for each:

```bash
uv run sportstools smart-bets                                  # stakes as a share of a bankroll
uv run sportstools smart-bets --bankroll 500                   # stakes in dollars
uv run sportstools smart-bets --bankroll 500 --max-stake 5     # with your own maximum stake
```

Once you have set your [bankroll rules](#bankroll-rules), plain `sportstools smart-bets`
shows stakes in dollars that stay inside them, and the two flags can only lower a figure.

With made-up prices and `--bankroll 2000`:

```
Smart bets at Thu Dec 10, 4:00 PM EST
1 price at FanDuel and DraftKings beats the fair price by 1% or more, in 1 upcoming game.
Stakes are 25% of the Kelly amount on a budget of $2,000.00, with at most $40.00 on one game. Together they come to $2.93.

1. Dallas Cowboys moneyline +195 at FanDuel
     Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST
     Fair chance 34.3% from 6 books, which is a fair price of +192. Price seen 6 h 0 min ago.
     Estimated edge: 1.1%, or $1.14 for each $100 staked.
     Stake: $2.93, which is 25% of the Kelly amount.
     DraftKings has the same bet at +180.
```

- **Fair chance** is the same consensus the promotions use: the average, across the books
  that show the same line, of each book's prices with its margin removed. Your own two
  books are part of that average. A line counts only when at least four books price it.
- **Edge** is the expected profit for each dollar staked if the fair chance is right. It is
  a small estimate. Most posted prices lose money on average, so a list with nothing on it
  is the usual result, and an edge of 5% or more comes with a warning to check the price.
- **Stake** is a quarter of the Kelly amount unless `--kelly` says otherwise. It is never
  more than the maximum stake, which is 2% of the bankroll unless `--max-stake` sets it.
  Bets on one game share one maximum stake, and the stakes of a list never add up to more
  than the bankroll.
- **With bankroll rules**, the bankroll is what the rules and your bet log leave now: the
  budget, plus or minus your settled bets, less your own money on open bets. The maximum
  stake is the one in the rules. The stakes of a list also never add up to more than what
  is left before your loss limit, so the limit holds even if every bet on the list loses.
  Your own money on open bets counts toward the maximum stake on their game, so the list
  never takes a game past it. A bet logged with `--game` is matched to its game. One logged
  in your own words with `--event` names no game, so the list names it and says it is not
  counted: `bets link` matches it to its game, unless it is a parlay. A parlay's stake
  counts whole on each game its legs are matched to, once a game however many legs are on
  it, since losing any one leg loses it all. A parlay with a leg not matched yet counts on
  the games it is matched to, and the list names it and says so, whatever kickoff it was
  logged with, since a leg can be on a later game: `bets leg` matches a leg. A parlay logged
  in your own words with no leg matched names no game, so it is named with the other bets
  logged that way, and the list says that `bets leg` matches its legs. A bonus bet counts
  toward no game, because none of your money is on it. When the budget is spent or the loss
  limit is reached, the prices are still listed, with no stake and the reason. `--bankroll`
  and `--max-stake` can lower a figure for one run and never raise it. A rules file or a bet
  log that cannot be read stops the command.
- **A whole-number line can push.** A spread of 3 or a total of 44 can land exactly on
  the line, and the stake comes back. The books' prices leave that out, so for an NFL
  spread or total on a whole number the list says so and works the chance of a push into
  the edge: the share of past games that landed on the line, among the 400 or more games
  since 2015 whose closing line was nearest to it, from nflverse's results. A favourite of
  3 won by exactly 3 in about one game in ten. The fair price and the stake are the same
  with or without a push; only the edge shrinks. The results are read only when such a
  line could make the list, and kept for a day. If they cannot be read, the list says so and each
  such edge is a little high.
- **Player props** are read with `--props`, one game at a time, which costs a credit for
  each market in each game, so the command says what the read would cost first:

  ```bash
  uv run sportstools smart-bets --props player_pass_yds --cost          # the cost, nothing read
  uv run sportstools smart-bets --markets --props player_pass_yds --games Chiefs Lions
  ```

  `--markets` with nothing after it leaves out the moneylines, spreads and totals, and
  `--games` reads only the games those teams play. Props that could cost more than 20
  credits is not made unless `--max-credits` allows it; prices kept from the last ten
  minutes are not counted. A prop's fair chance is the consensus where four books price
  both sides of its line. Where none does, it is estimated from the nearest line they
  price in full, as for [profit boosts](#promotions), and the list says how rough that
  is. A prop is listed only where your Pennsylvania markets list has it. A whole-number
  prop line can push too, and that chance is not counted, so its edge says it is a
  little high.
- `--min-edge 2` lists only edges of 2% or more. `--markets h2h` reads only moneylines:
  each market read costs one credit, and prices are reused for ten minutes unless you
  pass `--refresh`. `--sport` reads another sport by its key at The Odds API.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Bet only what you can afford to lose: 1-800-GAMBLER is free and
confidential.

## Pennsylvania markets list

`pa-markets.toml` lists the markets offered in Pennsylvania at FanDuel and DraftKings, as
confirmed in the apps or listed ahead of that. `promos`, `smart-bets` and the web app
recommend a bet or a hedge only in a market on the list, at that book and for that sport,
and say which markets they left out. The fair chance still uses every book's prices. The
list comes with the repository and holds no personal data, so edit it in place:

```toml
[[market]]
books = ["fanduel", "draftkings"]     # the books you have seen it at in Pennsylvania
sport = "americanfootball_nfl"        # The Odds API's key for the sport
markets = ["h2h", "spreads", "totals"]
note = "Where and when you checked."  # optional
```

`markets` takes The Odds API's market keys, so a player prop such as `player_points`
goes on the list the same way. A competition's futures go on it with the competition's
key as the sport and `outrights` as the market, as in
`sport = "americanfootball_nfl_super_bowl_winner"`. It comes with these markets, at both
books: the game lines of the NFL, college football, the NBA, college basketball, the NHL,
the Premier League and La Liga, and the winner of a boxing or MMA fight; alternate spreads
and totals and the title futures of the four football and basketball competitions; the
NFL props the same-game parlays use, the NBA's points, rebounds, assists, threes and
points-rebounds-assists, and the NHL's anytime goalscorer. Each entry's note says which of
them have been confirmed in the book's app and which are listed ahead of that, to cover
everything the books offer there. Pennsylvania's rules let the Gaming Control Board
approve the NFL's moneyline, spread and total as wagers on professional games (58 Pa.
Code § 1401a.6), but neither book publishes its list of Pennsylvania wagers, so check a
market in the book's app before you rely on it, take out any it does not offer, and add
others as you see them. A market that is not on the list is never read, which also
saves credits, with one exception: a college game's spreads, which a same-game parlay
boost reads to tell how a moneyline goes with the total ("College basketball and college
football", under Promotions), and the report then says so. A list that is missing or
cannot be read stops `promos` and `smart-bets`, and `SPORTSTOOLS_MARKETS_FILE` points to
another file.

## Bet log

`sportstools bets` keeps a log of the bets you place, and reports on it. You enter each
bet yourself after placing it; the tool never reads a sportsbook account.

```bash
uv run sportstools bets add --book fanduel --game chiefs --market spreads \
    --pick chiefs --point -6.5 --odds -110 --stake 20     # log a bet you placed
uv run sportstools bets import ~/Documents/my-bets.csv   # or add a whole file of them
uv run sportstools bets list                             # every bet, newest first
uv run sportstools bets close                            # read closing prices before kickoff
uv run sportstools bets close --props                    # props and alternate lines too
uv run sportstools bets close --watch                    # keep running, read each near kickoff
uv run sportstools bets link 2 --game chiefs             # match a bet logged with --event
uv run sportstools bets leg 3 --game lions --market h2h --pick lions   # a parlay's leg
uv run sportstools bets leg 3 --game celtics --market h2h --pick celtics \
    --sport basketball_nba                               # its leg in another sport
uv run sportstools bets settle 1 won                     # record how bet 1 ended
uv run sportstools bets settle 1 lost --reason "picked wrong"   # change a bet's result
uv run sportstools bets edit 2 --stake 25                # correct a detail typed wrong
uv run sportstools bets remove 3 --reason "logged twice" # take out a bet logged by mistake
uv run sportstools bets player 2 "First Last"            # name the player of prop 2
uv run sportstools bets report                           # return, closing-line value, bonus bets
uv run sportstools bets summary --year 2026              # a year's winnings and losses
uv run sportstools bets bankroll                         # your rules, and what they allow now
```

The log is `bets.csv`, a plain CSV file that opens in a spreadsheet. It holds your real
bets, so git ignores it. [bets.example.csv](bets.example.csv) shows the columns with
made-up bets, and a file to import needs only `placed`, `book`, `event`, `market`,
`selection`, `odds` and `stake`. `--file` reads another log, and `SPORTSTOOLS_BETS_FILE`
changes the default. A bet imported twice is added once, and a bet corrected in the log,
matched to its game or removed is not added again by importing a file that has it as it was.
Git ignores only `bets.csv`, its history `bets.history.csv`, names that start with either
followed by a dot, and `bankroll.toml`, so keep any other file of real bets outside the
repository.

- **Adding a bet.** `--game` takes part of a team's name and looks the game up at The Odds
  API, which is free, so the bet can be given a closing price later. It finds the team's
  first listed game. When you log a bet later than you placed it, pass `--placed` and the
  day of the game, as in `--kickoff 2026-12-13`: a game that has ended is no longer
  listed, so the tool will not guess. A bet placed in play, or on a game that has ended,
  is logged with `--event`. `--event "Cowboys at Chiefs"` logs the game in your own words
  without a lookup or a key, and takes the game's start in `--kickoff`. `--market` is
  `h2h` for a moneyline, `spreads`, `totals`, `alternate_spreads` or `alternate_totals`
  for a spread or a total you took at another number than the book's main line, or any
  other name, such as `parlay`. A spread or a total on a looked-up game needs its line in
  `--point`. Odds are American, and `--bonus-bet` marks a stake that was a bonus bet. The
  lookup is for the NFL unless `--sport` names another sport by its key at The Odds API,
  as in `--sport basketball_nba`. For a player prop, give the player's full name in
  `--player` and the side in `--pick`, as in `--market player_pass_yds --player "First
  Last" --pick over --point 249.5`. The log keeps your own words for any market but a
  moneyline, a spread or a total, main or alternate, which are on a team and take no
  player. Nor does a parlay: each leg names its own player as it is matched with `bets leg
  --player`. A file to import can carry a `player` column too, and a log from before that
  column reads as it did. `bets player 2 "First Last"` names the player of a prop already
  in the log, such as one logged before that column or without `--player`, as the line
  `bets add` prints for it says. The bet's row without its player goes to the log's history
  (below), as `named`. Naming another player in place of one corrects the bet, as `bets
  edit` does (below), so on a settled bet it needs `--reason`. Naming the player of a prop
  logged without one needs no reason, and a reason given is kept with the earlier row.
- **Profit boosts.** Give `--odds` as the book listed them, before the boost, and the boost
  in `--boost`: `--boost 50` for a 50% boost on the profit. When the book caps the extra
  winnings, `--boost-cap 25` gives the most it adds, in dollars. The log keeps both beside
  the odds, in the `boost` and `boost_cap` columns, which a file to import can carry too;
  a log from before them reads as it did. While the bet is open, `bets list` shows what it
  would win with the boost.
- **Odds that must be typos.** Odds past -100,000 or +100,000 are refused wherever a bet is
  entered: `bets add`, `bets edit`, `bets import`, and on the web app the Add a bet and
  Correct bet forms and the Promotions page's forms that log a bet. The refusal says so:
  "Odds of -1,100,000 are past the limit of -100,000 or +100,000, so they are taken to be a
  typo." A file to import is held to the limit in its closing odds too, its legs' included,
  and a row past it stops the import at its line, as any row the checks refuse does, even a
  bet the log has already. A bet logged past the limit before it was set still loads and
  shows, and keeps its odds when anything else about it is corrected. The Promotions page's
  **Log this bet** holds the price the page gave to the limit as well, and the page
  recommends no bet past it, as the owner chose on 2026-12-25. How is Claude's: a parlay is
  held to +100,000 as to a promotion's own `max_odds`, no leg, hedge or boosted price past
  either limit is offered, and a parlay promotion whose every parlay of the legs it asks for
  pays more, as eleven legs at -110 each do, says so, as a boosted price past it does. The
  owner chose a limit on 2026-12-24
  ("A"), told that a bet at such odds now shows like any other, where one at -1e18 had
  stopped `bets list`, that a long parlay can pay more than +100,000, so a limit can refuse
  a real bet, and that a limit misses the likelier typo of a wrong digit, such as -1100 for
  -110. Claude had recommended no limit. Claude's choices, not the owner's, are the limit at
  exactly -100,000 and +100,000, from the option's "such as -100,000 or +100,000", and how
  it applies to an import and to the bets in the log already.
- **Settling.** The result is `won`, `lost`, `push`, `void` or `cash_out`. What the bet paid
  is worked out from the odds and any profit boost unless `--payout` gives it, which a
  cash-out needs.
- **Changing a result.** Settle a bet again to change its result, such as one picked wrong,
  with the reason, which must be given: `bets settle 1 lost --reason "picked the wrong
  result"`. Nothing is lost: the bet's row as it was goes to the log's history (below), with
  when it was changed and the reason, and the answer says what it won or lost before and
  now. It keeps the settle date it had, so it stays in the same year's summary, unless
  `--on` gives another, which the answer says, with the year's summary it moves to. A bet
  that keeps its result keeps its payout too, such as a dead heat's, unless `--payout`
  gives another, so `--on` with a reason changes only when it settled. A bet settled again
  just as it was is left as it is, and an open bet is settled without a reason. The web
  app's Bets page changes a result too.
- **Correcting a bet.** `bets edit 2 --stake 25` corrects a detail typed wrong, on an open
  bet or a settled one: `--book`, `--pick`, `--player`, `--point`, `--odds`, `--stake`,
  `--bonus-bet` or `--no-bonus-bet`, `--boost`, `--boost-cap`, `--placed` and `--note`, as
  many as you give, and the rest stay as they are. `--clear boost` takes a boost out with
  its cap, and `--clear` takes out a player, a line (`point`), a cap or a note too. The
  answer shows each detail as it is now and as it was. Nothing is lost: the bet's row as it
  was goes to the log's history (below), with when it was corrected and the reason, if
  `--reason` gives one, which a settled bet needs. What a settled bet won or lost is worked
  out again, but a payout that was given, such as a cash-out's, stays, which the answer
  says: settle the bet again to change it. A closing price is read for one side at one
  book, so changing the book, the pick or the player clears it, and so does changing the
  line of an alternate line, a player's too, whose price is read at your number, or of
  any other prop, read at the line nearest yours. It can be read again until the game
  kicks off. A main spread's
  or total's stays when its line is corrected, which the answer says: the book lists one
  closing line for each side, read whatever your line, and your line as corrected is
  compared with it, as after a fresh read. A price imported without its closing line has
  none to compare yours with, so only the prices are compared, which the answer says too.
  It stays too when the line is taken out of a bet not matched to its game, which can do
  without it, but the bet then has no closing-line value until it has its line again,
  which the answer says. A parlay's is made of its legs', so only its book clears theirs.
  A bet matched to its game was placed before kickoff, so a time after it is refused:
  remove a bet placed in play and add it again with `--event`. So is a time still to come.
  To correct the game, the sport, the market or a parlay's legs, remove the bet and add it
  again too. The web app's Bets page corrects a bet as well.
- **Removing a bet.** `bets remove 3 --reason "logged twice"` takes a bet logged by
  mistake out of the log, open or settled. It first shows the bet and asks
  `Remove bet #3, because "logged twice"? [y/N]`: only `y` or `yes` then Enter removes it,
  and any other answer, Ctrl+C or Ctrl+D (Ctrl+Z then Enter on Windows), even after a `y`,
  leaves it in the log. The answer is read wherever the command has an input,
  `docker compose exec -T` and `ssh` included, and from a pipe or a file only `y` or `yes`
  then a line end removes it: `echo y |` does, `printf y |` does not. Through `exec -T`, or
  `ssh` without `-t`, Ctrl+D after a `y` only passes the `y` on, so the command waits: a
  second Ctrl+D leaves the bet, but an Enter still removes it. Where the input is not a
  terminal and ends before any answer, as with `< /dev/null` (`< NUL` on Windows), `ssh -n`
  or an empty pipe, nothing is removed and the command exits 0, but it was not run as it
  should be, so a warning on stderr says to add `--yes`, which removes the bet without
  asking. Ctrl+D alone typed through `exec -T`, or `ssh` without `-t`, cannot be told from
  that, so it warns too. An input the command itself cannot read at all, closed with `<&-`
  or opened only for writing as nohup leaves it, is an error, exit code 1: the bet is not
  removed, and the error says to add `--yes`. Through `exec -T` such an input warns
  instead, since `docker compose` reads it in the command's place and passes on only its
  end. A bet that changed while the question waited, such as by a closing price read, is
  not removed. One removed elsewhere meanwhile, as from the Bets page, is said to be, with
  when and why, in place of the line that says it is still in the log or the warning. Once
  removed, the bet is printed again. Nothing is lost: its whole row moves
  to the log's history, a CSV file beside the log named after it, `bets.history.csv` beside
  `bets.csv`, with when it was removed and the reason, which must be given. A settled bet
  removed no longer counts in the report or in its year's summary, and its number is never
  given to another bet by `bets add` or `bets import`. The history's first columns are
  `changed`, `change` and `reason`, where `change` is `removed`, `resettled` for a result
  changed, `corrected` for a detail corrected, `matched` for a bet matched to its game or
  `named` for a prop given its missing player with `bets player`, and the rest are the
  log's, so a removed row copied back into the log without those three puts the bet back. A
  command given the number of a bet removed says when it was removed and why. A new bet's
  number depends on the history, and so does a change that keeps a row there, so one that
  cannot be read stops `bets add`, `bets import`, `bets link`, `bets player`, `bets edit`,
  `bets remove` and a change of result, naming the file and the line, and `bets remove`
  says so before it asks. The web app's Bets page removes a bet too.
- **Closing-line value.** `bets close` reads the price at your own book for each open bet
  whose game kicks off within the hour, or the minutes `--within` gives, and the fair
  chance across the books at that moment. It costs one credit for each kind of market,
  reads nothing when no game is about to start, and has to be run by you before kickoff:
  The Odds API sells past prices on paid plans only. Run it again nearer kickoff and the
  later price replaces the earlier one. The report then shows how often your price beat the
  close, which says whether your picks beat the market long before the win-loss record
  means anything. A boosted bet is compared at its price before the boost, since the
  boosted price beats the close by the boost alone, and what the boost added is shown
  beside it. A spread or total with no line gets no closing price.
- **Closing prices without running anything.** `bets close --watch` keeps running and
  reads each open bet's closing price 10 minutes before its game kicks off, or the minutes
  `--lead` gives, once a game. It reads the log again every 5 minutes, so a bet you add or
  correct while it runs is picked up, and every game kicking off at the same time is read
  in one call. So it costs one credit for each kind of market your open bets are on, for each
  kickoff time with an open bet: a week with moneylines and spreads in three NFL kickoff
  windows costs 6 credits, and a bet in every window on all three markets about 20,
  against the free plan's 500 a month. Each read is a fresh one, not one kept from the
  last ten minutes. Player props and alternate lines are left out unless you add
  `--props`, which reads them one game at a time at up to a credit for each market
  read. A read that fails, or whose prices can't be written because the log is open
  elsewhere, is tried once more a minute later. A game that has started is not read, so a
  computer that was asleep at the time misses it. When the month's credits are used up,
  The Odds API refuses the read at no cost, and the watch says so. Stop it with Ctrl+C.

  The NFL moves games after you may have logged a bet on them: week 18's times are set
  only after week 17, and late-season games can move to another day. So each time the
  watch looks at the log while a bet waits for its read, it also reads The Odds API's
  list of games, which is free. A game listed at another time gets its new kickoff in
  the log, and the watch says so and reads it before the new time. For a day after a
  kickoff in the log has passed with no closing price read, the watch still looks for that
  game in the list, so a game moved later while the watch was stopped, asleep or unable to
  read the list is still read at its new time. A game moved earlier that has already
  kicked off when the watch sees it gets no closing price. If the list can't be read, the
  watch says so once and goes by the kickoffs in the log.

  The watch runs where the log is. For the hosted copy that is the server, where it runs
  on its own with `--props` (Hosting). On a computer, leave it running in a
  terminal, or start it when you log in: on Linux with a `systemd --user` service or a
  `@reboot` line in `crontab -e`, and on Windows with WSL from Task Scheduler, with a task
  that runs at log on and starts `wsl.exe -- bash -lc "cd ~/SportsTools && uv run
  sportstools bets close --watch"` with your own folder in place of `~/SportsTools`. What
  it prints names your bets, so if you send it to a file, keep the file outside the
  repository or give it a `.log` name, which git ignores.

  The watch, the web app and the commands can all change the log at once. Each change
  holds it, through a `bets.csv.lock` file beside it, from reading the log to writing it
  back, so none writes over another's change. One that waits more than 10 seconds for
  another says the log is busy and changes nothing. Nothing holds the log while it asks
  The Odds API: prices are kept in the log as it is once they are read, and `bets link` or
  `bets leg` refuses, to try again, if the bet changed while its game was looked up.
- **Props.** A player prop on a looked-up game, with its player in `--player` and its line,
  gets a closing price too, but only with `bets close --props`. Props are read one game at
  a time, at up to a credit for each prop market on the game, so `bets close` alone lists
  the props it left and what they could cost, and `--props` says the cost as it reads them.
  A game read in the last ten minutes costs nothing again, unless `--refresh` is given.
  When your line has gone, the nearest one is taken and the report says how far it moved,
  except for a player's alternate line (below).
  Its `--market` must be The Odds API's key, such as `player_pass_yds`. A game whose props
  the provider will not read, such as for a misspelled key, is reported with the reason,
  and every other closing price is still saved.
- **Alternate lines.** A spread or a total taken at another number than the book's main
  line, such as over 52.5 when the main total is 44.5, is logged with `--market
  alternate_spreads` or `--market alternate_totals` and its number in `--point`. Log it
  that way, not as `spreads` or `totals`: a main line is compared with the book's main
  line at the close, however far that has moved, which for an alternate line would be a
  comparison with another bet altogether. An alternate line's closing price is the
  book's price at your own number, among its alternate lines or as its main line if that
  has moved there by kickoff, and its fair chance is the consensus of both, as the
  promotions value it. It is read with the props, one game at a time with `bets close
  --props` or `--watch --props`, together with the game's main spread or total, at up to 2
  credits for the game, or 1 when the main market is read with every game anyway. When
  the book no longer shows your number, the bet gets no closing price rather than one at
  another number. A player's alternate line, such as over 274.5 in
  `player_pass_yds_alternate`, closes the same way, at your number or not at all, and is
  read together with his main market, `player_pass_yds`, at up to 2 credits for the game.
  Books mostly show such a line with the over alone, so its fair chance at the close is a
  rougher estimate, the one the promotions make for a line with one side
  ([Promotions](#promotions)), and a book whose line in full is too far away adds nothing
  to it.
- **Bets in your own words.** A bet logged with `--event` gets a closing price once it is
  matched to its game: `bets link 2 --game chiefs` looks the game up, which is free, and
  replaces your words with the game's. The bet's row in your words goes to the log's history
  (above), as `matched`, so importing the file it came from again does not add it a second
  time. `--pick` gives the side as the book names it when your words name no team,
  `--player` the player of a prop, `--point` a missing line, and `--kickoff` the day of a
  game placed a while ago. The web app's Bets page does the same under each such bet.
- **Parlays.** Log a parlay with `--market parlay` and how many legs it has in `--legs`,
  then match each leg to its game with `bets leg`, giving its `--game`, `--market`,
  `--pick` and, where it needs them, `--player` and `--point`. A leg can be an alternate
  line, by its own market as above. Its game is looked up in the parlay's sport, unless
  `--sport` names the leg's own, as in `--sport basketball_nba`. The legs are kept in the
  log's `legs` column, and `bets close` reads each leg's close within the hour before its own
  game, as `--watch` does near each leg's kickoff. A parlay logged from the Promotions page
  has its legs matched already. Once every leg has a close, the parlay's closing price is the
  closes of its legs multiplied together. A same-game parlay gets none, since a book prices
  it as a whole, and nor does a parlay where a leg's line moved, since the closes are then
  prices for another bet. Match every leg of those all the same: `exposure` and the stake
  limits of `smart-bets` count a parlay on the games of its matched legs, and the list says
  how many are left. A leg the parlay has already is refused, since a leg can't be taken out
  again.
- **Return.** Profit as a share of your own money staked on settled bets, overall and at
  each book. A bonus bet's stake is not your money, so it is not counted as staked.
- **Bonus bets.** Once a bonus bet has been won, lost or cashed out, the report says what
  your bonus bets returned in cash as a share of their face value, and what they were
  worth at the closing fair chance: what a win pays times that chance, for each one whose
  close is on the line you took. A push or a void is left out, since it comes back as a
  bonus bet to play again. Each figure says how many bets it rests on, with a ± of about
  two standard errors. What they returned swings a long way, since one at +400 returns
  nothing or four times its face, so it takes hundreds of bets to settle; the worth at the
  close settles in a few dozen. The report counts the ones with no worth at the close and
  says why: logged without what a closing price takes, no closing price, the line moved
  (on any leg, for a parlay), or no fair chance read. Log a bonus bet on its game, with
  `--game`, in a market that gets a closing price, so it can get one. The promotions still
  count a bonus bet at 70% of face value, and the report does not change that. In the
  closing-line value, a bonus bet's price is compared with the close like any other, but
  it is left out of the average edge, which is worked out for a stake of your own money and
  misstates a bet whose win pays without its stake. When every bet with a closing fair
  chance is a bonus bet, the report says there is no edge to give. So the bet's own closing
  line, in `bets close`, `bets list` and the web app, says what the bonus bet was worth at
  the closing fair chance, boost included, as a share of its face value, where a bet of your
  own money has its edge: "The bonus bet was worth 76% of face value at the closing fair
  chance."
- **Year-end summary.** The winnings, losses and net of the bets that settled in a year,
  overall and at each book, to keep with your tax records. It reports totals from the log
  and does not calculate tax. It is only as complete as the log, so check it against each
  book's own account history.

### Bankroll rules

Set a budget, a maximum stake and a loss limit once, in `bankroll.toml`, which git ignores
too:

```bash
cp bankroll.example.toml bankroll.toml    # then set your own three figures
uv run sportstools bets bankroll
```

```toml
budget = 500          # the money set aside for betting
max_stake = 25        # the most to put on one bet
loss_limit = 100      # the most to lose in one loss_period
loss_period = "month" # or "week", which runs Tuesday to Monday, or "year"
```

`bets bankroll --rules` reads another rules file, and `SPORTSTOOLS_BANKROLL_FILE` changes
the default. `since = 2026-09-01` leaves out the bets placed before the day the budget was
set.

The bankroll moves with the log: settled bets add to it or take from it, and your own
money on open bets is held back. The same open stakes count against the loss limit until
they settle. `bets bankroll` shows the most the rules allow on a new bet, which is zero
once the budget is spent or the loss limit is reached, and `bets add` says so when a stake
you logged was over the rules. `sportstools smart-bets` takes its stakes from the same
rules and never suggests one beyond them. `sportstools promos` does not set its stakes by
them, because a promotion's terms and a hedge's sums do, and it marks a stake or a hedge
that is over them. If gambling is a problem for you or someone you know, call
1-800-GAMBLER (1-800-426-2537).

### Backups

`sportstools backup` puts the bet log and its history, the promotions and the bankroll rules
in one archive, `sportstools-YYYYMMDD-HHMM.tar.gz`, named for the time in UTC it was made,
and deletes the archives older than 7 days (`--keep DAYS`), except the newest. A file you
haven't made yet, such as the history before a bet is first matched to its game, given its
player, corrected, given another result or removed, is left out. The archives go in
`backups` in the data folder, or where `--to DIR` says, and on Linux and macOS only you can
read them. `--nightly` keeps running and backs up once a day after 03:00 UTC (`--hour`),
which is how the hosted copy backs up (Hosting). To restore one, unpack the file you want
over the current one, after setting that aside:

```bash
cp bets.csv bets.csv.before-restore
tar -xzf sportstools-20261221-0330.tar.gz bets.csv
```

Keep the log's history, `bets.history.csv`, as it is when you restore the log: it only
gains rows, so an older copy would lose the bets removed since the backup, and the earlier
rows of those changed, and the removed bets' numbers could be given again. A bet removed
since then is back in the restored log, to remove again, and one changed since then, such as
corrected or matched to its game, is back as it was, to change again. Restore the history
only when it cannot be read, after setting it aside too.

## Backtest

`sportstools backtest` replays past weeks to check the projections and the confidence
figures that `start-sit` shows. It projects each week from only the results before it,
deals the best-projected players into made-up leagues, runs the start/sit code on every
team and then grades each call against what the players went on to score. The teams of
each made-up league then play each other in pairs, and the chance to win that `matchups`
gives the favourite is graded against which lineup scored more. It reads no league and
needs no key or username unless you pass `--league`.

```bash
uv run sportstools backtest                          # the latest season and the one before
uv run sportstools backtest --seasons 2024 2025      # other seasons
uv run sportstools backtest --seasons 2021 2022 2023 2024 2025 2026   # more weeks, steadier figures
uv run sportstools backtest --league dynasty         # under one league's scoring and lineup
uv run sportstools backtest --html reports/backtest.html   # with a calibration chart
uv run sportstools backtest --source baseline        # grade the baseline in place of the usage model
uv run sportstools backtest --compare --seasons 2020 2021 2022 2023 2024 2025 2026   # the two side by side
```

With made-up seasons, and some rows left out:

```
Backtest of the projections and the start/sit confidence
Season 2026: 17 finished weeks replayed, 476 projections graded.
Scoring: standard, with 0.5 points for each reception.
Projections: the usage model, built from snaps, targets, carries, the matchup and team totals.
Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K with a bench of 6 (seed 1).
Spreads: the typical past miss times 0.99, the setting the weekly commands use with these projections (MODEL_SPREAD_SCALE).

Start/sit calls: 1,190 graded
  Stated          Calls   Average    Right   Difference      Verdict
  60% to 70%        361     65.6%    74.0%   +8.4 ± 6.4      too cautious
  80% to 90%        227     84.1%    88.5%   +4.5 ± 4.8      in line
  All calls       1,190     71.5%    78.9%   +7.4 ± 3.6      too cautious

  Brier score: 0.169. A 50% guess on every call scores 0.250, and lower is better.
  Best-fitting spread: 0.82 times the spreads used. Anything from 0.71 to 0.96 fits these 17 weeks about as well, so the calls would have fitted better with narrower spreads. The spreads used already hold the setting of 0.99 (MODEL_SPREAD_SCALE), so the setting that fits best is 0.81, and 0.70 to 0.95 would do about as well. That range is wide because the weeks are few: more seasons narrow it, and more leagues hardly do.
  Calls stated at 80% or more: across 289 calls the starter was projected 6.1 points ahead and finished 6.0 ahead (-0.1 ± 0.6), which is inside its margin, so the projected gaps held up.
  Two players in the same game: 499 calls, stated 71.7%, right 78.6% (+6.9 ± 5.6, too cautious).
  Link between two players in the same game: -0.02 ± 0.03 across 1,564 pairs who could meet in one call (teammates -0.11 and opponents +0.05). 0 is no link, and 1 is two scores that rise and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK), which fits the pairs taken together but not the teammates and opponents alone, so one setting may not be enough for both.

Chance to win a matchup: 85 games graded
  Chance          Games   Average      Won   Difference      Verdict
  60% to 70%         31     64.8%    61.3%   -3.5 ± 17.9     in line
  All games          85     63.0%    64.7%   +1.7 ± 10.2     in line

  The favourites were given 63.0% on average and won 64.7% of their games, which is in line with each other.
  Best-fitting team spread: 0.94 times the spread of each game's gap. Anything from 0.61 to 1.45 fits these 17 weeks about as well, so the spreads behind the chance to win are the right size as far as these weeks can tell.

Projections against results, for players projected for 5 points or more
  Pos   Players  Projected  Scored   Bias  Typical miss  Average miss  Within 1  Within 2
  RB        136       12.2    12.3   +0.1           4.4           3.7       62%       99%
```

- **Stated against right.** The calls are grouped by the confidence they stated. If the
  figures are sound, the calls that said 70% were right about 70% of the time. The margin
  after each difference is what chance alone would do, counting each week as one unit, and
  the verdict says whether the difference is outside it.
- **Matchups.** The made-up teams are paired in the order they were dealt, which is at
  random, and each game is told from the side of the team the chance to win favours. The
  chance is the one `matchups` gives two lineups before kickoff. Kickers count, and so do
  team defences and individual defenders in a lineup that starts them, and only players who
  went on to play are counted, so a real week holds more surprises. The best-fitting team spread is the one
  multiplier on the spread of every game's gap that would have made the chances fit best:
  above 1 the games were less certain than the chance to win said.
  On 2026-12-26 a run over the 2013 to 2026 seasons under half-point scoring, 241 weeks
  with 20 leagues a week and seed 1, graded 28,920 games: the favourites were given 62.3%
  on average and won 61.5% (-0.8 ± 0.7), and the best-fitting team spread was 1.07, with
  1.01 to 1.14 fitting about as well. Seed 2 gave -0.6 ± 0.65 and 1.06 (1.01 to 1.12). So
  the chance to win runs a little high, most in the 70% to 80% band (-2.0 ± 1.5). The
  chance to win puts `SAME_GAME_LINK`, 0, on every pair of players in one game, a link
  measured only on pairs who could meet in a start/sit call, which never sets a
  quarterback against a receiver. `scripts/position_links.py` measures the link for every
  pair of positions in one game, teammates and opponents apart, and runs the same check
  again with the links clearly apart from 0 put in. Over the same weeks a quarterback came out at +0.36 ± 0.02
  with his own receivers (9,757 pairs), +0.27 ± 0.03 with his own tight ends (4,806) and
  +0.23 ± 0.04 with the other quarterback (2,263), but with those links the check still
  came out at -0.8 ± 0.7 and 1.07: a quarterback and his receivers are on the two teams
  of one matchup in only a few games. So the links are not why the chance runs a little
  high. `scripts/matchup_lean.py` takes the check apart, and on 2026-12-27 it found two
  reasons over the same weeks. Receivers projected high run too high: a projected difference
  of 1 point between two starting receivers was worth 0.85 ± 0.07, where running backs and
  quarterbacks were in line. And the players who start miss about 3% further than their
  spreads say, because one spread covers five points of projection and starters sit high in
  the 5 to 10 step. With both put right the check comes out at -0.1 ± 0.7. With a full point
  for each reception, which has a spread setting of its own, the chance was in line as it is
  (-0.3 ± 0.7). No setting was changed (ROADMAP.md, Other features, item 2).

  ```bash
  uv run python scripts/position_links.py                  # 2013 to the last season, 20 leagues a week
  uv run python scripts/position_links.py --seed 2 --least 1000
  uv run python scripts/matchup_lean.py                    # the same weeks, 2 to 3 minutes
  uv run python scripts/matchup_lean.py --seed 2 --ppr 1
  uv run python scripts/matchup_lean.py --set wr_usage_decay=0.8   # the usage model with a setting changed
  ```

  `scripts/matchup_lean.py` also sets three other shapes of spread beside the one in use, which
  gives one spread to every five points of projection: a line between those steps, the same with
  steps half as wide, and one straight line. None of them is in use. It gives them the same spread
  setting, so the check with both faults put right now comes out at -0.2 ± 0.7.
- **Scores.** The Brier score and the log loss put one number on all the calls, to compare
  one projection model with another. The best-fitting spread is the one multiplier on
  every +/- figure that would have made the calls fit best, with the range of multipliers
  that fit the weeks replayed about as well.
- **What the figures rest on.** Every margin and range counts a week as one unit, because
  the made-up leagues of one week share its players. So the figures rest on the finished
  weeks replayed, not on the number of calls. More `--leagues` deal the same weeks again
  and steady the figures only a little. More `--seasons` are what narrow a margin: two
  seasons are about 30 weeks, and a setting fitted on them is good to about one part in
  ten either way.
- **The spread setting.** Every +/- figure is the typical past miss times its source's
  spread setting, a named setting in `src/sportstools/projections/spread.py`.
  `MODEL_SPREAD_SCALE`, for the usage model, is 0.99: on 2026-12-17 a run over the 2013 to
  2026 seasons under half-point scoring, 240 weeks, fitted best with every spread about 1%
  narrower, at 0.99 with 20 leagues a week and 1.00 with 60. Anything from 0.96 to 1.03
  fitted about as well, a range that leaves out the 1.06 the model had used until then.
  The held-out 2020 to 2026 seasons alone gave 0.98 and 0.99. `BASELINE_SPREAD_SCALE`, for
  the baseline, is 1.06: over the 2016 to 2026 seasons, 188 weeks, it fitted best between
  1.07 and 1.08, with 1.02 to 1.12 fitting about as well. Both settings were checked
  again on 2026-12-17 with no points and a full point for each reception, over the 2013
  to 2026 seasons: the model fitted best at 0.98 and 1.02 and the baseline at 1.09 and
  1.08, and each range held the setting in use then. The
  backtest grades the spreads with the setting in them, so a range that holds 1.00 means
  the setting still fits. The same line gives the setting that would fit best and the
  range around it. Change a setting only when it falls outside that range on a run over
  many seasons. Those runs left out the Rams' players to 2015, the Chargers' to 2016 and
  the Raiders' to 2019 (see **Which seasons** below). With today's code, replayed without
  those players and then with them, the model's best setting under half-point scoring went
  from 1.00 to 1.01 over the 2013 to 2026 seasons and from 1.02 to 1.04 over 2013 to 2019,
  where with a full point for each reception it went from 1.03 to 1.04. The other fits run
  again over several seasons moved by 0.01 or less. Every range held its setting either
  way, apart from the model's with a full point: over 2013 to 2026 that range started just
  above 0.99 with those players or without them, and over 2013 to 2019 it did once they
  were counted (ROADMAP.md, Phase 7). Run again on 2026-12-25, the 2013 to 2026 range
  starts at 0.992, still just above 0.99, but the 2013 to 2019 range starts at 0.988, which
  holds it (the next note). So the model has a second setting,
  `MODEL_FULL_POINT_SPREAD_SCALE`, 1.03: its best fit with a full point for each reception
  over 2013 to 2026 with those players counted, with 0.995 to 1.064 fitting about as well.
  The owner chose on 2026-12-24 to add it. Claude had recommended keeping one setting,
  since none of the owner's leagues scores a full point a catch; one gives tight ends half
  a point more, which brings theirs to a full point, so there the setting changes only those
  tight ends' spreads. A player whose catch scores
  half a point or less in your league, counting any bonus for his position's catches, gets
  0.99, and one whose catch scores a full point or more gets 1.03, so a tight end whose
  premium brings his catch to a full point gets 1.03 in a half-point league. Applying it
  by player that way, to every position, and giving a catch between half a point and a
  full one a setting in proportion between the two, which was not measured, were Claude's
  choices. The baseline keeps 1.06 for every scoring: its range with a full point, 1.05 to
  1.12, holds it. The backtest's `Spreads:` line names the setting it replayed with, and
  with `--league` adds any position whose catches score another. The best-fitting spread
  gives that position's setting times the one multiple fitted on every call, since the
  calls are not fitted by position.
- **The full-point setting on seasons it was not fitted on.** 1.03 was fitted over 2013 to
  2026, which holds the seasons that would test it. A script replays those seasons with the
  backtest's code, the usage model and a full point for each reception, fits the setting on
  the 2013 to 2019 calls alone, and grades the calls from 2020 on at that fit, at 0.99 and
  at 1.03. It reads nflverse's statistics, no league of yours, and prints only totals:

  ```bash
  uv run python scripts/full_point_spread.py                  # fitted on 2013 to 2019, graded on 2020 to the last season
  uv run python scripts/full_point_spread.py --fit-last 2016 --leagues 5
  ```

  For each setting it prints the log loss, the Brier score, and what the calls stated
  against how often they were right, with the backtest's verdict, then each setting's log
  loss less 0.99's with its 95% margin, counting each week as one unit. Its run of
  2026-12-25, with 20 leagues a week and seed 1, fitted 2013 to 2019 best at 1.039, with
  0.988 to 1.093 fitting about as well. On 2020 to 2026 the log loss at 1.04, that fit
  kept to two places, less the log loss at 0.99 was -0.000001 ± 0.000203, and at 1.03 it
  was -0.000018 ± 0.000164. So neither did better than 0.99 by more than the margin. The
  owner chose on 2026-12-25 to keep 1.03 (ROADMAP.md, Phase 7).
- **Fitting the usage model's settings again.** The usage model's settings were fitted on
  2013 to 2019, and a script fits them again: each setting in turn on those seasons, to the
  smallest typical miss, then each that moved, alone and all together, tested against
  today's settings on 2020 to the last season. Those that do better alone are also tested
  together, and each on top of the others. How fast a player's older games stop counting is a
  setting for each position. The script changes no setting, reads nflverse's statistics and no
  league of yours, and prints only totals:

  ```bash
  uv run python scripts/refit_usage_model.py                     # every setting, one pass
  uv run python scripts/refit_usage_model.py --settings snap_weight,yards_prior --passes 2
  ```

  A pass takes about 10 minutes. The run is best after week 18, once the season is whole.
  A trial on 2026-12-28 found four settings doing better on 2020 to 2026 than today's by more
  than the margin: `snap_weight` at 0.8, `wr_usage_decay` at 0.8, `baseline_weight` at 0.3 and
  `yards_prior` at 1.5. Together they cut the typical miss from 6.513 to 6.498 points, a little
  flattered since they were picked on those seasons. No setting changes until the real run
  (ROADMAP.md, Phase 7).
- **Kickers.** Kickers were projected too far apart: until 2026-12-27 a projected gap of 1
  point between two of them was worth about 0.4 points in what they scored. A script fits how
  hard a kicker is pulled towards the average one, on 2013 to 2019, and tries it on 2020 to the
  last season. It counts the kickers who had tried a kick in the games their projection rests
  on, changes no setting, reads nflverse's statistics and no league of yours, and prints only
  totals:

  ```bash
  uv run python scripts/kicker_pull.py                           # about 40 seconds
  uv run python scripts/kicker_pull.py --everyone                # those who had tried no kick too
  ```

  It found a pull of 12 games, where kickers had 1, as the players on offence do. On 2020 to
  2026, 3,567 projections in 122 weeks, that cut the typical miss from 4.73 to 4.61 points,
  with the average squared miss lower by 1.11 ± 0.34. A projected gap of 1 point is now
  worth 0.79 ± 0.19, so kickers are still a little too far apart. A call between two kickers
  says 56.1% on average and is right 55.2% of the time, where it said 60.4% and was right
  54.3%. The owner chose the 12 on 2026-12-27 (ROADMAP.md, Phase 7, Kickers).
- **Weeks 1 to 3.** Every spread is measured on weeks 4 and later, including the spreads
  of weeks 1 to 3, whose projections rest on few or none of the season's games. A script
  checks them against the later weeks on past seasons, with the backtest's code. It reads
  nflverse's statistics, no league of yours, and prints only totals:

  ```bash
  uv run python scripts/week_one_spread.py                       # both sources, 2014 to the last season
  uv run python scripts/week_one_spread.py --first 2020 --sources model --ppr 0.5
  ```

  For weeks 1, 2, 3 and 4 and later it prints what the start/sit calls in `--leagues`
  made-up leagues stated, how often they were right and the multiple of the spreads shown
  that fits them, and for players projected for `--min-points` or more their typical miss
  over the spread shown, with that figure over the later weeks' and a 95% range from
  drawing the seasons again. It starts in 2014, the first season whose week 1 has last
  season's snap counts behind it for the usage model. On 2026-12-24, over 2014 to 2026,
  week 1's spreads were about as honest as the later weeks', and no week has a setting of
  its own. That run left out the Rams' players to 2015, the Chargers' to 2016 and the
  Raiders' to 2019, and was not taken again with them. Measured over 2013 to 2026 from the
  backtest's replays, without them and then with them, each week's figure for the players
  moved by 0.01 or less (ROADMAP.md, Phase 7).
- **Week 1's lean for three groups.** Week 1's projections rest on last season's games,
  which may describe badly a player on a new team, and tight ends and running backs. A
  script replays week 1 of past seasons with the backtest's code, measures how far each
  group's projections leant, fits a multiple of the projected points on 2014 to 2019 and
  tests it on 2020 to the last season. It reads nflverse's statistics, no league of yours,
  and prints only totals:

  ```bash
  uv run python scripts/week_one_bias.py                         # both sources, half a point a catch
  uv run python scripts/week_one_bias.py --sources model --ppr 0,1 --min-points 0
  ```

  For each group it prints the average miss with its 95% margin and the points scored over
  the points projected, on the fitted and the tested seasons, then the multiple and what it
  does to the squared miss on the tested seasons, with its margin. A multiple would be used
  only if it cut the squared miss by more than the margin. On 2026-12-26 none did: players
  on a new team scored about 11% less than projected, but a multiple of 0.86 cut the
  squared miss by less than chance does, and tight ends were projected about right before
  2020 and too high after. So week 1's projections are as they were (ROADMAP.md, Phase 2).
- **The gaps behind the confident calls.** A call is confident when the starter is
  projected well ahead of the other player. For the calls stated at 80% or more, the
  backtest compares that projected gap with the gap the two players finished with. When
  the starters fall short of their projections by more than the margin, the calls are
  too confident because the gaps were projected too wide, and no spread setting cures
  that: it is a matter for the projections. Over the 2016 to 2026 seasons the calls
  stated above 90% were right about 87% of the time, and this was the cause: the starter
  was projected 16 points ahead and finished 14 ahead.
- **Same game.** Two players in one game might score well or badly together, which
  would make a call between them surer or less sure than their +/- figures say. The
  confidence holds that as `SAME_GAME_LINK`, a named setting in
  `src/sportstools/lineup/confidence.py`: 0 treats the two scores as independent, and 1
  as rising and falling as one. It is 0, because across the 2025 and 2026 seasons the
  misses of two players in the same game had nothing in common, and over the 2013 to
  2026 seasons it came out at 0.00 with no points, half a point and a full point for
  each reception. The backtest measures the link from every two players in one game who
  could meet in a call, whichever teams they were dealt to, and gives it for teammates
  and for opponents too. The measured link is the figure to put in the setting after a
  later run. Calls between two players in the same game are still scored apart from the
  rest, but they are few, and they change with the teams dealt. When that line is outside
  its margin and the link is not, run it again with more `--leagues` or another `--seed`
  before reading much into it.
- **Projections against results.** Bias, the typical miss and how often a result fell
  inside one spread and two, by position, for players projected for `--min-points` or more.

### The baseline against the usage model

`--compare` replays the weeks twice, once with each projection source, and prints the two
side by side. It takes the same options as the rest, apart from `--source` and `--html`.
With made-up seasons, which are nothing like real ones, and some rows left out:

```
Backtest of two projection sources, side by side
Season 2026: 6 finished weeks replayed, 168 projections made by both sources.
Scoring: standard, with 0.5 points for each reception.
First source: the baseline, an average of each player's recent games.
Second source: the usage model, built from snaps, targets, carries, the matchup and team totals.

Typical miss, for players either source projected for 5 points or more
  Pos   Players  baseline     model  Difference      The model was
  RB         48      4.40     10.96  +6.55 ± 2.74    further off
  K          22      2.57      2.57  +0.00 ± 0.00    the same
  All       162      3.82      9.31  +5.49 ± 0.76    further off

Average miss and bias, for the same players
       Average miss                          Bias
  Pos    baseline     model  Difference        baseline     model
  All        3.13      7.87  +4.73 ± 0.47         +0.03     +7.56

Lineups: 60 picked by each source from the same made-up rosters
  Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K with a bench of 6 (seed 1).
  Points a lineup scored: the baseline 97.48, the model 97.48. The difference is +0.00 ± 0.00, which is inside the margin, so no difference is shown.
  The best lineup there was, picked with the results in hand, scored 101.78.

Result: the model did not beat the baseline. Its projections were further off by more than the margin, and its lineups scored no more points.
```

- **Same players, same weeks.** Only projections both sources made are scored, and a
  player counts in the tables when either source projected him for `--min-points` or
  more. A difference is the model's figure less the baseline's, so a miss below 0 is a
  closer projection.
- **Margins.** Each margin is on the difference itself, measured week by week, so it is
  much narrower than the margin on either source alone. A difference inside its margin is
  what chance alone would do.
- **Lineups.** Each week the players the two sources together rate best are dealt into
  made-up rosters. Each source picks its best lineup from the same roster, and the points
  those lineups went on to score are compared.
- **The result line.** The model beats the baseline only when its typical miss is smaller
  by more than the margin and its lineups do not score fewer points by more than theirs.
  Otherwise the line says that it did not, or that these weeks do not show it either way.
- **Which seasons.** The model's settings were fitted on the 2013 to 2019 seasons, so
  those seasons flatter it and the report says so. Replay 2020 or later to grade it
  fairly. Snap counts start in 2013, so earlier seasons run the model without them.
  nflverse's schedules call the Rams STL to 2015, the Chargers SD to 2016 and the Raiders
  OAK to 2019, and the backtest counts each under today's name, so their players are graded
  in those seasons too.

Without `--compare` the report grades the usage model alone, and `--source baseline` grades
the baseline alone: its calibration bands, the spread that fits its calls best and the
check on the gaps behind its confident calls.

`--ppr 1` changes the points for a reception under standard scoring. `--league` takes the
scoring, the starting slots, the bench and the number of teams from one of your Sleeper
leagues; it reads that league's rules and none of its rosters. `--teams`, `--leagues` and
`--seed` change how the made-up leagues are dealt, and the same seed gives the same
results. `--first-week 4` skips the weeks with little of the season to go on.

Each run is also kept for the [web app](#web-app)'s Backtest page, which shows the last
one with its calibration chart. The runs are kept in a small SQLite file in your user data
directory, outside the repository (`SPORTSTOOLS_DATA_DIR` moves it), and only the last 20
stay. A run with `--league` is kept too, and it names that league, as the terminal does.
A run with `--compare` prints to the terminal only and is not kept.

The first run of a season downloads nflverse's player statistics, schedules, snap counts
and table of players, and DynastyProcess's table of player ids, through `nflreadpy`, into
your user cache directory. Nothing is written to the repository unless `--html` points
there. With `--league` the page names your league, so keep it under `reports/`, which git
ignores.

What it cannot tell you: only players who went on to play are counted, so injuries and
late scratches are outside it; the leagues are made up, so your own rosters' calls can
differ; and each replayed game uses the betting line as it stood near kickoff, where the
weekly commands see an earlier one. The usage model's replay does read each week's injury
report as it stood before kickoff, so an absent player's chances are handed on as they
would have been then.

## Odds

`src/sportstools/odds/` holds the three pieces that `promos`, `smart-bets`,
`bets add --game` and `bets close` stand on:

- **Odds maths.** Conversion between American and decimal prices, a book's margin and the
  fair price with the margin removed, expected value, hedges, arbitrage and Kelly staking.
  A bonus bet, which pays its profit without the stake, is handled wherever it changes the
  sum.
- **A client for [The Odds API](https://the-odds-api.com/).** It lists games for free, and
  reads prices only for the markets and the books it is asked for, because each market
  costs a credit. Prices are cached in your user cache directory for ten minutes and the
  list of games for an hour, every price carries the time the book last showed it, and the
  credits left are kept between runs.
- **The consensus fair chance.** The average, across the books that show the same line,
  of each book's prices with its margin removed, as [Promotions](#promotions) and
  [Smart bets](#smart-bets) describe.

### Futures at The Odds API

The Odds API lists each competition with futures, such as the Super Bowl or a golf major,
as a sport of its own, with one event and one market, `outrights`. Its documentation shows
the market in the US region but does not say which books price it, so check before a
promotion depends on it:

```bash
uv run sportstools futures                                          # the competitions with futures; free
uv run sportstools futures americanfootball_nfl_super_bowl_winner   # which books price one; 1 credit
```

The second reads the competition at the books a fair chance is averaged over, and says for
each whether it prices the whole field, part of it or none of it, with FanDuel and
DraftKings first. It recommends nothing. `--refresh` reads again instead of reusing prices
from the last ten minutes.

### Checking the estimate for a line with one side

`sportstools check-estimate` measures the estimate that [Promotions](#promotions) make for
a line a book shows with one side. It reads games that have not kicked off, in kickoff
order, each for one player prop market and its alternate lines, taking the markets in
turn. Wherever one book shows a line with one side and another book prices the same line
in full, it sets the estimate against the other books' fair chance, and prints the miss
by how far the line's price is from the book's line in full, inside the limit in use and
outside it, beside what taking nothing out of the price would miss and how far books that
price a line in full differ from each other.

```bash
uv run sportstools check-estimate                       # 20 NFL games, two markets, 40 credits at most
uv run sportstools check-estimate --max-credits 20      # spend less
uv run sportstools check-estimate --sport basketball_nba --markets player_points player_rebounds
```

Each game read costs a credit for each of its two markets: about two credits a game. The
reads stop before the next one could take the credits used past `--max-credits` (default
40), and the command prints the credits used and what The Odds API reports is left. Its
answers are kept for ten minutes like any other, so running it again at once costs
nothing. `--max-games` (default 20) sets the most games, and `--markets` takes player prop
markets that have alternate lines at The Odds API.

To use the client, create a key on The Odds API's free plan, which gives 500 credits a
month, and set `ODDS_API_KEY` in `.env`. The key is sent in a request header, so it never
appears in a URL, the cache, a log or an error message. The tool only ever reads prices.
It never logs in to a sportsbook, and every bet is placed by you, by hand.

## Web app

`scripts/serve.sh` builds the web app and starts the service behind it. Open
<http://127.0.0.1:8000> in a browser on the same computer. Under WSL, a browser on Windows
usually reaches it at <http://localhost:8000>.

```bash
scripts/serve.sh              # build, then serve at http://127.0.0.1:8000
scripts/serve.sh --port 9000  # another port; every option of `sportstools serve` works
```

It needs [Node.js](https://nodejs.org/) with npm, as well as uv: Node 22 from 22.22.2,
Node 24 from 24.15, or Node 26 or newer. The first run installs the web app's packages
into `web/node_modules`, and later runs install them again only when
`web/package-lock.json` has changed.

The pages show what the commands print. The wording and every figure come from the same
code the command line runs, so the two cannot disagree:

- **Leagues.** Every league for `SLEEPER_USERNAME`, with your team, its record, the
  lineup's summary line, how many changes it asks for, how many calls are coin flips and
  how many lineup alerts it has. A team without calls, such as one Sleeper lists no game
  for in the playoffs, one whose league's season is over or one cut from a guillotine
  league, shows only why. A [guillotine league](#guillotine-leagues) shows no record beside
  your team, here or on any other page.
- **Alerts.** What `alerts` prints: in each league, every slot in the lineup as set that
  will not score or may not, with the bench players who could take it. An empty slot or a
  starter who is out is marked apart from a questionable one. Each league's name leads to
  its lineup.
- **Exposure.** What `exposure` prints: each game still to finish with your starters,
  your opponents' starters and your open bets on it, the players in more than one lineup
  or bet, and the bets on no one game. Its notes name a league's Lineup and Matchup tabs
  where the command line names `start-sit` and `matchups`, and the Bets page's forms for
  naming a prop's player, which are there until its game kicks off.
- **Draft.** What `draft` prints: in each league, every snake or linear draft that is not over,
  with whose pick it is, your next one, the latest picks, the best players still there and your
  picks so far, or why none is followed. The card with whose pick it is is marked while you are
  on the clock. The page reads each draft again every 30 seconds while it is on your screen,
  and at once when you come back to it, until every draft is over. If a read fails, the drafts
  stay as they were, with when they were read and what went wrong, and the next read tries
  again. The values behind the ranking are worked out when the page is first opened and every
  15 minutes from then, or when you press "Refresh from Sleeper", so a trade of players during
  a draft may take that long to show. **Show 15 more** lists more of the players still there,
  as `#/draft?top=30`. Each league's name leads to its Values tab. Between seasons it goes on
  for a dynasty league's rookie draft, as `draft` does.
- **League page.** Six tabs. Lineup has the recommended lineup with a confidence for
  each call and the reasons behind it, and the bench with the chance each player outscores
  a starter, or why there are no calls, in `start-sit`'s words. Matchup has what
  `matchups` prints: the chance to win the week's matchup, or in a playoff round over two
  weeks the round, as set and with the changes, the riskier or steadier choice, and both
  teams' starters with their points and spreads. In a guillotine league it has the chance
  to survive the week's cut in their place, with the table of teams left and your starters. Waivers has the waiver targets with a
  drop and a bid for each.
  Playoffs has what `playoffs` prints: the chance to make the playoffs while the regular
  season has games left, with each team's record, points and chances, then the chance to
  win the title and the next match on the way, and each team that can still win it with
  its chance to reach the final and to win it. In a guillotine league it has the chance to
  be the last team left in their place, with the table of the teams left. It has no week
  picker, because it always looks ahead from the week it is now. Trade has what `trade`
  prints: pick the team to trade with, tick your players to give and theirs to get, with
  each team's rookie picks after its players in a dynasty league, and **Look at this trade** shows
  what it does for both teams, week by week, with the drops and pickups it makes and the
  players' values. What is ticked stays in the address, as
  `#/leagues/8001/trade?give=101&get=201`, so a reload or a shared link shows the same trade.
  A trade that cannot be looked at, such as one naming a player who has since changed teams,
  says why under the form. A pick is in the address by an id of its own, as in
  `give=pick-2027-1-4`: its draft, its round and the roster it began with. The place you expect
  a pick to fall can be given only on the command line. Values has what `values` prints: your
  players' values, in a dynasty league your rookie picks', then the league's 20 most valuable
  players with who has each, and **Show 20 more** lists more of them, as
  `#/leagues/8001/values?top=40`, until every player with a value is listed. On a phone each
  player is a block, with nothing to scroll sideways: the player, then his figures three to a
  line, each after its title. Trade and Values count every
  season a dynasty league's players are projected to play: the pages have no `--seasons`.
  Between seasons both go on for a dynasty league, without a week to pick, and say which
  seasons they count, and so does its Waivers tab, as [`waivers`](#waivers) does then. The
  Leagues page links to the Values tabs under its line that the season is over, and an address
  from before the league was renewed shows the renewed one.
  Where the command line's notes name
  `sportstools backtest`, `start-sit` or `waivers`, the notes on these tabs, the alerts and
  the review name the Backtest page and the league's Lineup and Waivers tabs.
- **Promotions.** What `promos` prints: each active promotion in `promos.toml` with its
  best play, with and without a hedge. Opening it takes promotions that are over out of
  the file, as `promos` does. Under each best play is **Log this bet**, and under its hedge
  **Log the hedge**. Place the bet yourself in the sportsbook's app first: the button only
  records it in your bet log, and it places no bet and reaches no sportsbook. The form opens
  with the report's odds and stake, for you to change to what the app gave you. With a
  profit boost, give the odds as they are before the boost, which is kept beside them with
  its cap. The bet is logged on its game, so it can get a closing price, and noted with its
  promotion's name. A bonus bet is marked as one, and a parlay across games keeps each leg on
  its game. When the hedge is for a bet other than the best play, that bet has **Log the
  first bet**. A few things to know:
  - A bet the page says isn't worth using can still be logged, since the log should hold
    every bet you place.
  - The service works the promotion out again from the prices the page shows, for no credits.
    A bet it no longer recommends is not logged, and the page says how to log it yourself.
  - A bet already in your log for the same promotion is not logged again, and the page says
    which number it has.
  - A deposit match, and a bet-and-get over several bets, have no button, since their
    wagering is no one bet: log each bet with **Add a bet**.
  - A no-sweat bet, parlay insurance and a bet-and-get are logged as ordinary bets, since the
    log holds no refund or reward. A boosted price is logged at the boosted odds, so its
    closing-line value counts the boost. An Early Win paid early on a team that then loses is
    settled as won.
  - A futures bet is logged on its competition and gets no closing price.

  Under a parlay boost, each same-game parlay listed has a box for the price the book's app
  offers. Checking it says what `promos --same-game N --price ODDS` says, with the `bets add`
  command that logs it when it is worth taking. A check uses the prices the page shows and
  reads none, so it costs no credits, and a pair that has changed since the page loaded is
  not checked. Under a price worth taking is the same **Log this bet** form, which opens with
  the price checked and its stake, for you to change to what the app gave you. It adds the
  bet to the log as that command would, with its legs matched to the game. It checks the odds
  you give again first, so a price not worth taking is not logged. Once the parlay is in your
  log for that promotion, from the form or the command, the page says so and does not log it
  again, though you can still check its price.

  **Add a promotion** adds one to `promos.toml`, with a box for each setting its kind
  takes, and makes the file when there is none yet. It goes at the end of the file as a
  `[[promotion]]` table, as you would type it, and every line already there stays as it
  was. A promotion that is over already, or whose name another one has, is not added, and
  a value that cannot be used is named by its box, such as "Fill in Amount, in dollars."
  Under each promotion, **Remove** takes it out of the file once you have used it, with
  the comment lines just above it, after asking. Neither reads prices.
- **Smart bets.** What `smart-bets` prints with its defaults, with the stakes held to your
  bankroll rules when your rules file exists.
- **Bets.** What `bets report`, `bets list`, `bets bankroll` and `bets summary` print, on
  three tabs: the log with its return and closing-line value, the bankroll rules and where
  they stand, and the year's record. The log can be narrowed to the open bets. **Add a bet**
  logs a bet you have placed with the fields of `bets add`, and says what that command
  would: the game can be looked up by a team's name, which costs no credits, so the bet can
  get a closing price. The game is looked up in the sport chosen, the NFL unless you pick
  college football, the NBA, college basketball, the NHL or MLB, as `--sport` does. Under
  each open bet, **Settle** records how it ended, as `bets settle` does, with what the book
  paid back for a cash-out. Under each settled bet, **Change result** opens the same form at
  the result it has, with a box for the reason, as `bets settle --reason` does: the service
  keeps the bet's earlier row and the reason in the log's history and says what it won or
  lost before and now. Under every bet, open or settled, **Correct bet** corrects its
  details, as `bets edit` does: the form starts from the bet as the log has it, and only
  the boxes you change are sent. One you empty is taken out, if the bet can do without
  it, a boost with its cap. A settled bet needs a reason, and the form says first what
  clears a closing price, which a main spread's or total's line does not. **Remove
  bet** takes a bet logged by mistake out of the log, as `bets remove` does, after asking
  why: the service keeps its whole row and the reason in the log's history and says what
  it removed. A bet that changed after the page showed it, such as by settling elsewhere
  or a closing price read, is not settled, changed, corrected or removed: the page shows
  it as it is now, with what the service said, to try again if it should still change. A
  change of result, a correction or a removal keeps what was picked and typed, and Settle
  keeps the result picked while the bet is still open; one settled elsewhere meanwhile
  shows the result it has, to pick again, and stays among the open bets until you leave
  the page. Under an open bet logged in your own words, **Match to its game** looks its
  game up by a team's name, as `bets link` does, so it can get a closing price, and asks
  for its line or its player when the bet was logged without one. Under a parlay, **Match
  leg** matches its legs one at a time, as `bets leg` does, each in the parlay's sport unless
  you pick another, and asks how many legs it has until that is known. Under a prop matched
  to its game without its player, **Name its player** names it, as `bets player` does.
  **Match to its game** and **Name its player** keep the bet's earlier row in the log's
  history too; matching a leg keeps none, since the parlay's own words stay. None of them
  costs credits. **Match leg** is offered under an open parlay until every leg is matched,
  whether or not it can get a closing price, and the other two only while the bet still can,
  before its game kicks off. Above the bets, **Closing prices** says which open bets kick off in the next 60 minutes, or which is
  next. **Read closing prices** reads them, as `bets close` does, and **Read all closing
  prices** reads the player props and alternate lines as well, as `bets close --props`
  does. Each button says what its read costs before you press it. What the page says about
  the log names these buttons and forms where the command line names its commands.
- **Review.** What `review` prints, on four tabs. Lineups has, for one league at a time,
  the lineups you set against the best there was each week and the tool's own, with the
  season in a few sentences, the table week by week and what each lineup would have
  changed. Its League dropdown lists your leagues in the season and starts on the first;
  only the league picked is read and reviewed. The league stays in the address, as
  `#/review?season=2026&week=8&league=8001`, so a reload or a shared link keeps it, and
  it stays as you change the season or the week. A league you are not in that season
  falls back to the season's first. Draft, Trades and Waivers have what `review draft`,
  `review trades` and `review waivers` print, for every league: each pick against its
  going rate and what was still on the board, what each side of a trade got, and what
  each pickup and drop did next, with what the waiver claims in the league went for. Each
  tab reviews the latest season you have leagues in, and keeps the season you pick as you
  change tabs. Lineups also reviews one finished week alone.
- **Backtest.** The last backtest run, from this page or from the command line, with its
  calibration chart and tables. "Run the backtest" runs it with the defaults, which takes
  a few minutes.
- **Settings.** Which Sleeper username the service reads, whether an Odds API key is set
  (never the key itself), the version, the sources of its data and how to install the app.
  Its settings are read-only: they still live in `.env`. Under Notifications, a device
  turns the lineup alerts and the weekly digest on or off for itself and sends itself a
  test, as [Lineup alerts](#on-your-phone-before-each-round-of-kickoffs) describes.

Under every page is the notice at the top of this README: a personal project, affiliated
with nobody, not betting advice, for people aged 21 and over, with the 1-800-GAMBLER
helpline. Its words are the service's, and a test holds them to this file's.

The leagues, alerts, league and exposure pages have a **week picker**. It lists this week
and the later weeks of the season that have games, and marks this one. The week you pick
stays in the address as you move between pages. A week that is over is not shown, because
each lineup is read as it is set now. The page links instead to that week's review, which
grades the lineup you set then, as `sportstools review --week 8` does for week 8. A
season that is over links to the review of the whole season. After week 18 that is what each
of these pages shows, a league's Playoffs tab included, until there is a week 1 of the next
season to look at and you have a league in it. Only a dynasty league's Trade and Values tabs
[go on](#between-seasons), and its Waivers tab, which says [when moves open](#waivers).

"Refresh from Sleeper" on a page asks Sleeper again instead of using the cached answers.
The first page after the service starts takes longer, because it loads past results and
measures the spread of past projections.

**Opening a page never spends credits of The Odds API.** The Promotions and Smart bets
pages show the prices last read, by either the app or the command line, for up to 24
hours, with when they were read and each price's own age. Only the "Read prices" button
reads new ones, and on the Bets page only the two buttons that read closing prices. Each
button says what the read costs in credits before you press it, and prices under 10
minutes old are reused at no cost, as on the command line. Before any prices are read,
the Promotions page lists your promotions as you entered them.

The service reads your leagues, your promotions, your bet log and your bankroll rules. It
changes none of them but the bet log and the promotions file. It changes the bet log only
when you add, match, name the player of, settle, correct or remove a bet or read closing
prices on the Bets page, or log a bet on the Promotions page, as the `bets` commands
would, keeping the row of a bet as it was in the log's history when you match it to its
game, name its player, correct it, change its result or remove it, and the promotions file
only when you add a promotion or remove one on the Promotions page. It cannot change a
lineup, make a waiver claim or place a bet: those stay with Sleeper and you. The pages
load nothing from outside the service: no fonts, scripts or logos. Besides the answers it
caches in your user cache directory, as the command line does, the bet log with its
history and the promotions file, the only things it writes are the backtest runs it keeps,
the devices that turn notifications on and, on a network, a hash of each login's token, in
the SQLite file described under [Backtest](#backtest).

**It listens on this computer only, unless told otherwise, and there it asks for no
password.** On any address other devices can reach, such as `--host 0.0.0.0` for a phone
on your home network, it asks for one, and it will not start without both:

- **https**, with `--tls-cert` and `--tls-key`, so the password never crosses the network
  in the clear. [On a phone](#on-a-phone) says how to make the certificate.
- **A password**, which `uv run sportstools password` sets. It asks for the password twice,
  with nothing shown as you type, and takes 12 to 1,024 characters. Only a slow hash of it
  (scrypt) goes in `.env`, as `SPORTSTOOLS_PASSWORD_HASH`, and the password itself is never
  kept, logged or shown. Run it again to change the password, then start the service again.
  Every device logged in with the old one then has to log in again.

A device without a session then gets the login page and nothing else: every answer under
`/api` needs a session, but for logging in and out and the notice under the page. The app's
own files load without one, since they hold no data and the login page is part of them. A
login lasts 30 days on the device, also when the service is started again, so the app
installed on a phone stays logged in. The Settings page says until when, and has a Log out
button. After five wrong passwords in a row, each one makes the next try wait twice as
long, from a second up to a quarter of an hour.

The session is a random token in a cookie that the page's scripts cannot read, sent only
over https and only with the app's own requests. The service keeps only a hash of it, in
the SQLite file described under [Backtest](#backtest), so logging out ends the session even
for a copy of the cookie. [Hosting](#hosting) runs it on a server, where only your own
devices can reach it.

### Installing it

The app can be installed, so it opens in a window of its own from the desktop or a home
screen. The Settings page has the steps for each kind of device, and a button where the
browser offers one. Chrome and Edge make no offer on a device where the app is installed
already, and the page then says so.

- **On this computer** it installs from `http://localhost:8000` as it is, in Chrome or Edge:
  from the install icon in the address bar, or from the menu, under Cast, save, and share
  in Chrome and under Apps in Edge.
- **On a phone** a browser installs an app only over https, with a certificate the phone
  trusts, and the service asks for its password there, so it takes the steps under
  [On a phone](#on-a-phone).

The installed app still needs the service running, on your computer or the server, to
show anything new. It keeps its own pages, so it opens without the service, but it never
keeps an answer.

#### On a phone

These steps were tried on 2026-12-11 with an Android phone in Chrome, and with the service
under WSL on Windows, and on 2026-12-20 with the service on Windows itself, with WSL in
mirrored networking. The iPhone steps have not been tried yet.

While the service listens on your network, every device there can reach it, and the
password is all that keeps them out. Choose one you use nowhere else, and stop the service
when you are done.

1. **Find this computer's address on your home network.** On Windows, run `ipconfig` and
   take the IPv4 Address of the Wi-Fi or Ethernet adapter, such as `192.168.1.20`. Under
   WSL it is still Windows' address, because that is the one the phone reaches. The
   certificate is good for that address only, so reserve it in your router's settings,
   often called a DHCP reservation, to keep it from changing.

2. **Make the certificate.**

   ```bash
   scripts/phone-cert.sh 192.168.1.20
   ```

   It writes a certificate authority for the phone to trust, and the service's certificate
   and key, to `~/.config/sportstools/tls`. An authority on a phone can vouch for any site
   the phone visits. This one's name constraints let it vouch for your computer's address
   and for no other address or site name. The script also deletes its key once the
   service's certificate is signed, so nothing more can be signed with it, even by someone
   who copies the files.
   The certificates last a year. After that, or for a new address, delete the three files
   and run it again.

   Run it under WSL or Linux, or in Git Bash on Windows. Under Git Bash the folder is in
   your Windows profile, `C:\Users\<you>\.config\sportstools\tls`, and the script shows its
   paths in Windows' form, which PowerShell reads too.

3. **Set the password the app will ask for**, from the top of the repository, where `.env`
   is:

   ```bash
   uv run sportstools password
   ```

4. **Start the service on the network.** Stop it with Ctrl+C when you are done.

   ```bash
   scripts/serve.sh --host 0.0.0.0 --port 8443 \
     --tls-cert ~/.config/sportstools/tls/server.pem \
     --tls-key ~/.config/sportstools/tls/server-key.pem
   ```

5. **Under WSL, pass the port on from Windows.** This is for WSL's default networking,
   NAT, where WSL has an address of its own, which the phone cannot reach. In PowerShell,
   run as administrator:

   ```powershell
   $wsl = (wsl hostname -I).Trim().Split()[0]
   netsh interface portproxy add v4tov4 listenaddress=192.168.1.20 listenport=8443 connectaddress=$wsl connectport=8443
   New-NetFirewallRule -DisplayName "SportsTools 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private
   ```

   The rule opens the port only on a network Windows counts as private. If your home
   Wi-Fi is set to public, change it in Windows' network settings. WSL's address changes
   when WSL or Windows restarts, so after a restart run the first two lines again, with
   `set` in place of `add`.

   Skip the port proxy, the first two lines, if WSL uses mirrored networking
   (`networkingMode=mirrored` in `.wslconfig`). There WSL shares Windows' addresses, so the
   phone reaches the service at Windows' address as it is. The rule above is not enough
   there: traffic coming in to WSL also passes the Hyper-V firewall, which blocks it by
   default. Allow the port in that firewall too, in PowerShell as administrator:

   ```powershell
   New-NetFirewallHyperVRule -Name "SportsTools8443" -DisplayName "SportsTools 8443" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8443 -Profiles Private
   ```

   The ID stands for WSL. This is the rule in Microsoft's documentation of WSL networking,
   kept to private networks like the one above. It has not been tried with SportsTools
   yet.

   On a computer that runs the service without WSL, such as on Windows itself, skip the
   port proxy too. Its firewall may still need port 8443 open, as the third line above
   does.

6. **Check it from the computer**, in the shell where you started the service, from the
   top of the repository:

   ```bash
   uv run python -c "import ssl, sys, urllib.request as r; c = ssl.create_default_context(cafile=sys.argv[1]); print(r.urlopen(sys.argv[2], context=c).read().decode())" ~/.config/sportstools/tls/sportstools-ca.crt https://192.168.1.20:8443/api/notice
   ```

   It answers `{"lines":[...]}`. Every other path under `/api` answers 401 until you log
   in. The line runs as it is in PowerShell too, with the authority's Windows path in place
   of `~/...`: `$HOME\.config\sportstools\tls\sportstools-ca.crt` for certificates made in
   Git Bash, and for ones made under WSL a path such as
   `\\wsl.localhost\Ubuntu\home\<you>\.config\sportstools\tls\sportstools-ca.crt`. With
   the port proxy of step 5, or with the service on Windows itself,
   `Test-NetConnection 192.168.1.20 -Port 8443` in PowerShell also says
   `TcpTestSucceeded : True`.

   Two other checks need care:

   - **Windows' own `curl.exe`** needs `--ssl-no-revoke` as well as `--cacert`, because the
     authority names no list of revoked certificates. Without it, it stops at
     `schannel: the revocation status is unknown`. Certificates made by an older copy of
     the script, whose service certificate has the common name `SportsTools`, fail there
     even with it, with `schannel: error 0x00004000`. Windows reads that name as a site
     name, which the authority does not vouch for. The phone and OpenSSL, which the line
     above and the `curl` of WSL use, accept those certificates, so there is no need to
     make new ones for the phone.
   - **From WSL under mirrored networking, a service that runs on Windows** cannot be
     reached at Windows' address: the connection is refused. Run the check in PowerShell
     instead.

7. **Trust the authority on the phone.** Send `sportstools-ca.crt` to the phone, by
   Google Drive or email. It holds no secret: without its key it cannot sign anything.
   - **Android:** search Settings for "CA certificate", tap Install a certificate, then
     CA certificate, then Install anyway, and pick the file. The menus differ a little
     between phone makers.
   - **iPhone:** open the file to download it as a profile. Install it under Settings,
     General, VPN & Device Management, then turn on full trust for it under Settings,
     General, About, Certificate Trust Settings.

8. **Open it on the phone, log in and install it.** Go to `https://192.168.1.20:8443` and
   log in with the password from step 3.
   - **Android, in Chrome:** Chrome may ask for permission to find and connect to nearby
     devices, which newer versions of Android need before an app can reach another device
     on your network. Allow it. On the phone this was tried on, the page showed as not
     secure until it was allowed. If you dismissed the request, the permission is in the
     phone's settings for Chrome. Then tap the menu (⋮) and Install app.
   - **iPhone, in Safari:** tap Share, then Add to Home Screen.

   The installed app opens in a window of its own, and its Settings page says "Installed on
   this device".

To undo it all, remove the authority from the phone: on Android under Settings, User
credentials (search for it), and on an iPhone by removing the profile under VPN & Device
Management. Then delete both `~/.config/sportstools/tls` and the old
`~/.config/sports-tools/tls` if it exists. If you added the port proxy or a firewall rule
in step 5, run the lines for what you added in PowerShell as administrator:

```powershell
netsh interface portproxy delete v4tov4 listenaddress=192.168.1.20 listenport=8443
Remove-NetFirewallRule -DisplayName "SportsTools 8443"
Remove-NetFirewallRule -DisplayName "Sports Tools 8443" -ErrorAction SilentlyContinue
Remove-NetFirewallHyperVRule -Name "SportsTools8443"
```

### Hosting

The service can run on a server, so the app works away from home. It shares the server
NoNews runs on ([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)): a Docker
container behind NoNews's Caddy, at a subdomain of nonews.dev.

**Only your own devices can reach it.** Caddy asks each device for a client certificate
signed by a certificate authority (CA) of your own, and refuses a device without one in the
TLS handshake, before any request reaches the service. The service's password stays as a
second lock behind it. Nobody else gets as far as the login page.

| File | What it is |
|------|------------|
| `Dockerfile` | The service with the built web app, run as `sportstools serve --host 0.0.0.0 --behind-proxy` by a user of its own |
| `deploy/compose.yaml` | The `sportstools` service and its `data` volume, on the `sportstools-proxy` network that NoNews's compose file makes, with no port published; and `backup` and `backup-offsite`, which back the files up each night and copy the backups off the server; `close-watch`, which reads closing prices near each kickoff; `alerts-watch`, which sends the lineup alerts before each round of kickoffs; `digest-watch`, which sends the weekly digest before each week's first game; and `refresh-watch`, which fetches Sleeper's player list each day at 11:40 AM Eastern |
| `deploy/offsite.env.example` | The off-server bucket's settings, which only `backup-offsite` reads |
| `deploy/caddy/sportstools.caddy` | The site, which NoNews's Caddy imports from that folder |
| `deploy/client-certs.sh` | Makes the CA, and a certificate for each device |

`--behind-proxy` is for a service that only a proxy serving https can reach. The service
listens without https of its own, takes the device's address and scheme from what the
proxy forwards, and asks for the password on any `--host`, `127.0.0.1` included. The data
volume holds the bet log and its history, the promotions, the bankroll rules, their
backups, the store of logins, backtest runs, devices with notifications on, and digests
and lineup alerts sent, and the download cache. The image sets their paths, and the
server's `deploy/.env` holds only your Sleeper username, your Odds API key, the password's
hash and the key for notifications with its contact address, and `deploy/offsite.env` only
the bucket's settings.

The image, the compose file and the site are checked in CI: the image runs behind Caddy,
a request without a certificate, or with one from another CA, is refused, and a backup
reaches a stand-in for the bucket.

#### First setup

1. **Make the certificates on your computer, never on the server.** In Git Bash:

   ```bash
   sh deploy/client-certs.sh ca ~/sportstools-ca               # once: asks for a passphrase
   sh deploy/client-certs.sh device ~/sportstools-ca phone     # one for each device
   sh deploy/client-certs.sh device ~/sportstools-ca laptop
   ```

   Keep `~/sportstools-ca` outside the repository and in your own backups. Its `ca.key`
   signs the certificates, so whoever has it and its passphrase can let a device in. Each
   device's `.p12` has a password of its own, which the device asks for as it installs it.
2. **Point the subdomain at the server**, with an `A` record (and `AAAA` for IPv6), "DNS
   only" at Cloudflare as NoNews's are. The name appears in the public certificate logs once
   Caddy gets its certificate, so anyone can see it exists, but not reach it.
3. **Get the code and settings on the server**, beside NoNews:

   ```bash
   git clone https://github.com/JustinGOrefice/SportsTools.git && cd SportsTools/deploy
   cp .env.example .env && chmod 600 .env
   nano .env   # SLEEPER_USERNAME, ODDS_API_KEY, SPORTSTOOLS_PASSWORD_HASH,
               # SPORTSTOOLS_PUSH_KEY, SPORTSTOOLS_PUSH_CONTACT
   ```

   For the hash, run `uv run sportstools password` on your computer and copy the
   `SPORTSTOOLS_PASSWORD_HASH=` line it writes to `.env` there. For the key for
   notifications, copy the line `uv run sportstools push-key --print` prints there, and
   set the contact to a `mailto:` address of yours. Then copy the CA's
   certificate, and only that, from your computer:
   `scp ~/sportstools-ca/client-ca.pem <server>:SportsTools/deploy/caddy/`.

   Backups go to the bucket NoNews's own go to, under `sportstools/`, so the copier takes
   NoNews's settings for it, which only it reads:

   ```bash
   (umask 077; grep '^OFFSITE_' ~/NoNews/deploy/.env > offsite.env)
   ```

   NoNews's lifecycle rule deletes the copies there after 30 days if it covers the whole
   bucket. If it covers only NoNews's folder, add one for `sportstools/` in the provider's
   console.
4. **Turn the site on in NoNews's `deploy/.env`**, as NoNews's wiki (Hosting) says:

   ```bash
   SPORTSTOOLS_HOSTNAME=<the subdomain>
   SPORTSTOOLS_CADDY_DIR=/home/<you>/SportsTools/deploy/caddy
   ```

   Then, in NoNews's `deploy/`, check Caddy's configuration before Caddy restarts with it,
   so a mistake cannot take NoNews's sites down, and start it:

   ```bash
   docker compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
   docker compose up -d
   ```
5. **Start SportsTools**, in `SportsTools/deploy`: `docker compose up -d --build`. After a
   minute `docker compose ps` shows the service healthy, and `backup`, `backup-offsite`,
   `close-watch`, `alerts-watch`, `digest-watch` and `refresh-watch` running.
6. **Move your files onto the server**, from your computer, so that there is one bet log:

   ```bash
   for file in bets.csv bets.history.csv promos.toml bankroll.toml; do
     [ -f "$file" ] || continue   # the history is there once it keeps a bet's row
     ssh <server> "cd SportsTools/deploy && docker compose exec -T sportstools sh -c 'cat > /data/$file'" < "$file"
   done
   ```

   Then rename the copies on your computer, such as to `bets.csv.moved`, so that no
   command there writes to them by mistake.
7. **Install each device's certificate**, then delete the `.p12` wherever you sent it:
   - **iPhone:** AirDrop or email the `.p12` to it and open it, then under Settings,
     Profile Downloaded, Install. Safari uses it, and so should the app added to the home
     screen, though that has not been tried yet.
   - **Android:** under Settings, search for "certificate" and choose Install a
     certificate, then VPN and app user certificate, and pick the `.p12`. CA certificate
     refuses it: the phone needs no CA, since the site's own certificate is a public one.
   - **Windows:** open the `.p12`, choose Current User, and let Windows place it.

   The browser asks which certificate to use the first time: pick the one this device's
   `.p12` installed. The choice is remembered, so after a wrong one, or none, the site
   answers `ERR_BAD_SSL_CLIENT_AUTH_CERT` without asking again until the browser is closed
   for good (on Android, Force stop under its app info). Then open the subdomain, log
   in, and install the app as under [Installing it](#installing-it). Turn the notifications
   on under Settings, from the installed app on an iPhone.

#### Day to day

- **The bet log is on the server now**, so the `bets` commands run there:
  `docker compose exec sportstools sportstools bets list`. The web app's Bets page does
  most of what they do. `bets remove` asks before it removes a bet, and reads the answer
  typed through `exec -T` or `ssh` too. Only `y` or `yes` then Enter removes it: Ctrl+D,
  like any other answer, removes nothing. Without a terminal there (`exec -T`, or `ssh`
  without `-t`), Ctrl+D alone also warns that the input ended with no answer, since it
  cannot be told from no input at all, and Ctrl+D after a `y` takes a second Ctrl+D to
  leave the bet, since the first only passes the `y` on, and an Enter typed instead
  removes it. Give it `--yes` where there is no input to answer from, as with `ssh -n`,
  `< /dev/null` or nohup; without it, nothing is removed there, with a warning. `exec -T`
  reads the input in the command's place and passes on only its end, so one it cannot
  read, as under nohup, warns too rather than being an error.
- **Updates:** `git pull && docker compose up -d --build` in `SportsTools/deploy`. A change
  to `deploy/caddy/` also needs `docker compose restart caddy` in NoNews's `deploy/`.
- **A new device:** `client-certs.sh device ~/sportstools-ca <name>`, then install it.
- **A lost device:** make a new CA in a new folder, copy its `client-ca.pem` over the old
  one on the server, run `docker compose restart caddy` in NoNews's `deploy/`, and give each
  device you keep a new certificate. Change the password too.
- **Certificates run out:** a device's after 825 days and the CA's after ten years. Make
  new ones before then; `openssl x509 -enddate -noout -in ~/sportstools-ca/phone.pem` says
  when.
- **Closing prices:** `close-watch` runs `bets close --watch --props` on the server, so
  each open bet's closing price is read near its kickoff, player props and alternate lines
  included, at the credits that Bet log describes. `docker compose logs close-watch` shows
  each read. It names your bets, and only root on the server can read it.
- **Lineup alerts:** `alerts-watch` runs `alerts --watch` on the server and sends the alerts
  to each device that turned notifications on. `docker compose logs alerts-watch` shows each
  check. It names your leagues and players, and only root on the server can read it. The
  store in the volume keeps which alerts and rounds reached a device, which devices were
  sent each week's alerts with no game, and what a device whose push service could not take
  a notification is owed, so an update, which starts it again, does not send again an alert
  with no game, or a round, that reached one before, a device turned on in the middle of a
  week gets them at the next check, not at every update, and a device owed a notification
  gets it once. On a server set up before it came, add the key and the contact to
  `deploy/.env` as step 3 says, then update.
- **Weekly digest:** `digest-watch` runs `digest --watch` on the server and sends each
  week's digest 3 hours before its first kickoff, with the key and to the devices the lineup
  alerts use. `docker compose logs digest-watch` shows each. It names your leagues, and only
  root on the server can read it. The store in the volume keeps which weeks' digests were
  sent, and each device a digest is owed to, so an update, which starts it again, never
  sends one twice, and sends a device owed it the digest alone. It is held to 768 MB,
  twice the most it was measured to use, as it builds the projections.
- **Player list:** `refresh-watch` runs `refresh --watch` on the server and fetches
  Sleeper's player list each day at 11:40 AM Eastern, before the lineup alerts' check for
  the 1 PM games, as [The player list](#the-player-list-before-the-1-pm-games) says. The
  other containers read it from the cache in the volume, and leave the fetch to it, so the
  alerts and the digest go out with it. `docker compose logs refresh-watch` shows each
  fetch, and names no league or player. It needs no settings, so on a server set up before
  it came, update. It is held to 256 MB, over twice the most it was measured to use, as it
  never reads the list into players.
- **Backups**, as NoNews's are: each night after 03:00 UTC, `backup` puts the bet log and
  its history, the promotions and the bankroll rules in one archive in the volume's
  `backups/`, and keeps 7 days of them. Every hour `backup-offsite` copies each new one to
  the bucket under `sportstools/`, where it is never written over and the lifecycle rule
  deletes it after 30 days. `docker compose logs backup backup-offsite` shows each. To make
  one now: `docker compose exec backup sportstools backup --to /data/backups`.
- **Restoring a backup:** list them, set the current file aside, and unpack the one you
  want over it, with the service and `close-watch` stopped, away from a kickoff with an
  open bet, as Changing a file by hand (below) explains. Name `promos.toml` or
  `bankroll.toml` in place of `bets.csv` to restore that file instead. Keep the bet log's
  history, `bets.history.csv`, as it is: it only gains rows, so an older copy would lose
  the bets removed since the backup, and the earlier rows of those changed, and the removed
  bets' numbers could be given again. A bet removed since then is back in the restored log,
  to remove again, and one changed since then is back as it was, to change again.
  Restore the history only when it cannot be read, after setting it aside too, and leave out
  the names to restore every file only when they are all lost:

  ```bash
  docker compose stop sportstools close-watch
  docker compose exec backup ls /data/backups
  docker compose exec backup cp /data/bets.csv /data/bets.csv.before-restore
  docker compose exec backup tar -xzf /data/backups/sportstools-YYYYMMDD-HHMM.tar.gz -C /data bets.csv
  docker compose start sportstools close-watch
  ```

  For a copy from the bucket, download it in the provider's console, send it in, and unpack
  it the same way from `/tmp/restore.tar.gz`:
  `ssh <server> "cd SportsTools/deploy && docker compose exec -T backup sh -c 'cat > /tmp/restore.tar.gz'" < sportstools-YYYYMMDD-HHMM.tar.gz`.
- **Changing a file by hand:** the bankroll rules have no form in the app, so this is how
  they change. It also fixes what no form or `bets` command can, such as a row in the log
  that cannot be read. A bet logged twice is taken out with **Remove bet** or `bets remove`
  instead, which keep its row in the history, where deleting the row by hand would lose it
  and let its number be given again. A wrong stake, or another detail typed wrong, is
  corrected with **Correct bet** or `bets edit`, and a wrong result is changed with **Change
  result** or `bets settle --reason`, which keep the earlier row there too. The image has no
  editor, so the file is copied out, edited on the server, checked and swapped in whole. In
  `SportsTools/deploy`, with the stop, the check and the start for your file:

  ```bash
  file=bets.csv   # or promos.toml, or bankroll.toml
  docker compose stop sportstools close-watch   # promos.toml: sportstools; bankroll.toml: none
  docker compose exec backup sportstools backup --to /data/backups
  (umask 077; docker compose exec -T backup cat /data/$file > ~/$file)
  nano ~/$file
  docker compose exec -T backup sh -c "cat > /data/$file.new" < ~/$file
  docker compose exec backup sportstools bets list --file /data/$file.new       # bets.csv
  docker compose exec backup sportstools promos --list --file /data/$file.new   # promos.toml
  docker compose exec backup sportstools bets bankroll --rules /data/$file.new  # bankroll.toml
  docker compose exec backup mv /data/$file.new /data/$file
  docker compose start sportstools close-watch  # the ones stopped
  rm ~/$file
  ```

  What writes the file is stopped first: the service writes the bet log and the
  promotions, `close-watch` the bet log, and nothing the bankroll rules. Their changes take
  turns through a lock that a change from outside does not take, so a change of theirs
  between the copy out and the `mv` would be lost. The app is away until the service starts
  again. `close-watch` reads each game's closing price shortly before its kickoff, so an
  open bet whose game kicks off while the watch is stopped never gets one: change the bet
  log away from such a kickoff, which the Bets page's **Closing prices** names as the next.
  The file's commands run in `backup`, which has the service's image, volume and user.
  `cat` leaves the new file the service's own, where `docker compose cp` would leave it
  root's, and `mv` swaps it in at once, so nothing reads it half written. The check says
  what it cannot read in the copy; edit it again and send it in again until it reads, and
  only then `mv`. `promos --list` also takes a promotion whose time has passed out of the
  copy, as the app does when it reads the file. The backup made at the start is the undo,
  as under Restoring a backup. The copy in `~` holds your real bets or promotions, so it is
  deleted at the end.
- **Memory:** the service's container is held to 768 MB, twice the most it was measured
  to use, and each other container has its own limit, with the reason beside it in
  `deploy/compose.yaml`.

### The service

The service is a [FastAPI](https://fastapi.tiangolo.com/) app in `src/sportstools/api/`,
and `uv run sportstools serve` runs it without building anything. Its answers are JSON
under `/api`, described at `/api/openapi.json`:

| Path | What it answers |
|------|-----------------|
| `/api/health` | That the service is up, and its version |
| `/api/settings` | The settings page, with until when this device is logged in, and whether a device can turn notifications on |
| `/api/notice` | The notice under every page, which answers without a session |
| `/api/overview` | The Leagues page |
| `/api/alerts` | What needs fixing in each league's lineup |
| `/api/leagues/{league_id}/lineup` | One league's recommended lineup |
| `/api/leagues/{league_id}/matchup` | The chance to win one league's matchup |
| `/api/leagues/{league_id}/waivers` | One league's waiver targets |
| `/api/leagues/{league_id}/playoffs` | The chance to make one league's playoffs and to win its title |
| `/api/leagues/{league_id}/trade` | One league's other teams with their players and rookie picks, and what a trade (`?give=` and `?get=`, by Sleeper id or by a pick's `pick_id`, once for each) does for both teams |
| `/api/leagues/{league_id}/values` | Each player's value in one league (`?top=` for how many of the most valuable, 20 if left out), and your rookie picks' in a dynasty league |
| `/api/exposure` | What rides on each game, across leagues and open bets |
| `/api/draft` | Each league's drafts that are not over, read from Sleeper each time (`?top=` for how many of the players still there, 15 if left out), with `again`, the seconds after which to read them again, `null` once none is left to follow |
| `/api/review` | The lineups you set in one league of a season (`?league=`, the first if left out), against the best and the tool's own |
| `/api/review/draft` | The picks your teams made in a season's drafts |
| `/api/review/trades` | What each side of your teams' trades got afterwards |
| `/api/review/waivers` | What the players your teams picked up and dropped did next, and what each league's waiver claims went for |
| `/api/promos` | The promotions, from the prices last read |
| `/api/promos/same-game` | What a price is worth for a listed same-game parlay (`?promotion=`, `number=`, `price=` and `pair=`), from the prices last read |
| `/api/smart-bets` | The smart bets, from the prices last read |
| `/api/bets` | The bet log's report and every bet, each with its `version`, its details and, once settled, its result |
| `/api/bets/bankroll` | The bankroll rules and where they stand |
| `/api/bets/summary` | The year's record; `?year=2025` for another year |
| `/api/backtest` | The last backtest run, and whether one is running |

The Leagues page, the alerts, the exposure and a league's lineup, matchup, waivers, trade
and values take `?week=15` for a later week, and answer 404 for a week that is over, with
a `review` link to that week's review; the playoffs always look ahead from the week it is
now. Once the regular season is over, all of them answer 404 with a link to the season's
review, but for a dynasty league's trade, values and waivers, with no `week` and no `weeks`
to pick. Its trade and values count the seasons to come. Until the league is renewed, its
waivers say only that moves open again in the next season's league, and then they give what
[`waivers`](#waivers) gives in the renewed league. A dynasty league renewed before the
regular season is over gets those of the renewed league from then on, with no `week` and no
`weeks`, at the address of either league. The Leagues page's answer lists those
leagues under `kept`, until each has a week 1 of the next season. The reviews take
`?season=2025` for another season, and the lineups' `?week=8` for one finished week alone.
Each of them takes `?refresh=true` to skip the cache.

Eighteen more paths do something, and answer only a `POST` from the app itself:
`/api/promos/prices` and `/api/smart-bets/prices` read prices, `/api/promos/same-game/log`
logs a same-game parlay at the odds and the stake it was placed at, when those odds are
worth taking, `/api/promos/log` logs a bet the promotions recommend at the odds and the
stake it was placed at (`{"promotion": "Sunday bonus", "version": "...", "odds": 180,
"stake": 25}`, all required, with the `version` `/api/promos` gave the bet, answering 409 if
it is no longer recommended or is in the log already), `/api/promos` adds a promotion, with its
settings named as in `promos.toml`, `/api/promos/remove` takes one out by its name
(`{"name": "Sunday bonus"}`), `/api/bets` logs a bet placed, with the fields of `bets add`
as JSON, `/api/bets/{bet_id}/link` matches a bet to its game with those of `bets link`
(`{"game": "chiefs"}`), `/api/bets/{bet_id}/leg` matches a parlay's next leg with those of
`bets leg`, `/api/bets/{bet_id}/player` names a prop's player (`{"player": "First
Last"}`), `/api/bets/{bet_id}/settle` settles a bet or changes a settled one's result
(`{"version": "...", "result": "won"}`, both required, with the `version` `/api/bets` gave
it, `payout` for a cash-out and, to change a result, a `reason`, answering 409 if the bet
has changed since or a change's reason is blank), `/api/bets/{bet_id}/edit` corrects a
bet's details, with those of `bets edit` that change (`{"version": "...", "stake": 25}`, a
detail given as `null` taken out, and a `reason` for a settled bet, answering 409 as
settling does), `/api/bets/{bet_id}/remove` takes a bet
out of the log into its history (`{"version": "...", "reason": "logged twice"}`, with the
`version` `/api/bets` gave it and a reason, both required, answering 409 if the bet has
changed since or the reason is blank), `/api/bets/close` reads the closing
prices due, as `bets close` does (`{"props": true}` reads the props and alternate lines
too), `/api/backtest/run` runs the backtest, `/api/push/devices` keeps a device's
subscription so the lineup alerts and the weekly digest go to it (`{"endpoint": "...", "keys": {"p256dh": "...", "auth": "..."}}`, as the browser gives
it), `/api/push/devices/remove` stops sending to one (`{"endpoint": "..."}`) and
`/api/push/test` sends it a test. Each needs the header `X-SportsTools: 1`, which another website cannot send
through your browser. A value a path cannot use answers 422, saying which and why. On a
network, two more do: `/api/login` takes the password as JSON (`{"password": "..."}`) and
sets the session's cookie, and `/api/logout` ends the session.
There every other path answers 401 without a session, `/api/login` answers 401 for a wrong
password and 429, with a `Retry-After` header, during the wait after too many.

The front end is React and TypeScript in `web/`, built by Vite. To work on it, run the
service and Vite's dev server side by side. The dev server reloads on each change and
passes `/api` to the service:

```bash
uv run sportstools serve      # the service, on port 8000
npm --prefix web run dev       # the pages, at the address it prints
```

## Development

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
uv run pytest -m integration --no-cov   # the tests that call Sleeper, nflverse and The Odds API

npm --prefix web ci           # once, and after web/package-lock.json changes
npm --prefix web run lint     # oxlint, with typescript-eslint's strict type-checked rules
npm --prefix web run typecheck
npm --prefix web test         # vitest
npm --prefix web run build    # type check, then write web/dist
```

Tests run against synthetic data in Sleeper's, nflverse's and The Odds API's formats. Real
league data and provider responses are never committed. The web app's tests run against a
made-up league too, and never reach the service. The integration tests are skipped
unless asked for. The ones for The Odds API are also skipped without `ODDS_API_KEY`, and
one of them costs one credit.

Every check runs again in CI, which also audits the locked dependencies of both the Python
package and the web app, and reviews the dependencies a pull request adds. CI runs on Linux,
and runs the type check and the Python tests on Windows too, under Git Bash, so the code
that takes another way there, such as the bet log's lock, is checked on each pull request.
On Windows, run pytest from Git Bash as well: it has the bash and openssl that the tests of
`scripts/phone-cert.sh` need, and without them those tests are skipped. CodeQL scans
each pull request, and a ruleset blocks the merge while it reports a warning or a security
alert of medium or higher. `main` is protected: changes go through a pull request, the
checks must pass, and pull requests are squash-merged. Dependabot opens weekly pull
requests. Minor and patch updates merge themselves once CI passes; majors wait for review,
and so do updates to actions.

Claude reviews each pull request ([claude-review.yml](.github/workflows/claude-review.yml)).
It comments inline on each problem it finds, or approves the pull request if it finds
none. Merging needs that approval and every review thread resolved. Each push starts a
new review, and the approval has to come after the last push. GitHub keeps an earlier
approval when a push leaves the pull request's diff as it was, such as merging `main`
into the branch, so the ruleset asks for the last push to be approved as well. Claude
skips drafts, Dependabot's pull requests and any pull request that changes the workflow
file, because the action runs only the copy on `main`.

## Layout

```
src/sportstools/   the package
  sleeper/          the Sleeper client, its models, the lineup view, and the `refresh`
                    command, which fetches the player list at a set time each day
  projections/      past results from nflverse, the baseline, the usage model and the spread
  lineup/           the lineup optimizer, the confidence in each call, the report, the
                    alerts on the lineup as it is set, the chance to win the matchup, the
                    chance to make the playoffs and the chance to win the title
  waivers/          the free-agent pool, the ranked targets with drops and bids
  values/           each player's worth above a replacement player in a league, the age
                    curves a dynasty league's later seasons use, and the rookie picks each
                    team of one holds and what they are worth
  trades/           a trade's worth to both teams in it, from each team's lineups, and
                    its report
  draft/            a draft as it is held: the order of its picks, whose turn it is, and
                    the players still there, by a forecast until the season begins and by
                    the league's values after that, with its report
  exposure/         what rides on each game across the leagues and the open bets
  review/           past weeks' lineups against the best there were and the tool's own,
                    the draft's picks against the going rate, the trades and the waiver
                    moves, the `review` command, and the layout and HTML pages that the
                    web app and `review --html` share
  odds/             odds maths, the client for The Odds API, the consensus fair chance,
                    the NFL's team names and the Pennsylvania markets list
  promos/           promotion types, their valuation, the best-play search, the report and the
                    bets it recommends as the bet log takes them
  smart_bets/       the prices that beat the fair price, their stakes and the list
  bets/             the bet log, closing-line value, bankroll rules and the year-end summary
  backtest/         past weeks replayed to grade the projections, the confidence figures and one
                    projection source against another
  api/              the FastAPI service behind the web app, its login, and the `serve` and
                    `password` commands
  backup/           the `backup` command: dated archives of the bet log and its history,
                    the promotions and the bankroll rules, and the nightly loop
  push/             web push (its encryption and signing), the lineup alerts sent before
                    each round of kickoffs, the weekly digest sent before each week's first
                    game, and the `alerts --watch`, `digest` and `push-key` commands
  weekly.py         which week or season it is, and one week's lineup, waiver, value, trade,
                    alert, matchup, playoff and exposure work, shared by the CLI and the
                    service
  betting.py        the promotions and smart bets work, shared the same way
  store.py          the SQLite file that keeps backtest runs, login sessions, the devices
                    with notifications on and the digests and lineup alerts sent, for the
                    web app and the watches
  outline.py        a report's indented lines as an outline, for the web app and the HTML
                    pages
  places.py         where each league tool's notes send you next, on the command line or
                    in the web app
  cli.py            the command line
  clock.py          the time now, for the command line, the service and its login
  config.py         the settings, read from the environment and `.env`
web/                the web app: React and TypeScript, built by Vite
deploy/             the hosted copy's compose file, its Caddy site and the client
                    certificate script (Hosting); `Dockerfile` builds its image
tests/              pytest tests
scripts/            `serve.sh`, which builds and runs the web app, `phone-cert.sh`, which
                    makes the certificate a phone needs to install it, `github-setup.sh`,
                    which applies the repository's settings and rulesets, and the Python
                    scripts that measured the figures README and ROADMAP cite
                    (`backtest_stash.py`, `same_game_*.py`, `prop_*.py`,
                    `narrow_win_prop.py`, `early_win.py`, `college_same_game.py`,
                    `nba_same_game.py`, `rookie_picks.py`, `draft_forecast.py`,
                    `check_reseeding.py`, `kicker_pull.py`, `kicker_spread.py`)
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
