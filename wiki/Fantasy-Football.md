# Fantasy Football

This is the detailed guide to the fantasy-football reports, league rules and season behavior.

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
again and Sleeper cannot give it, or answers with something that is not a player list, a
copy up to a week old is used instead, and `start-sit` says so. Such an answer is never
kept. The cache is what holds the list to one fetch a day, so while it cannot be written, as
on a full disk, the list is not fetched, and a list the cache had no room for is not fetched
again for a day. The copy up to a week old is used then too, and with none the command stops
and says why. `sportstools refresh` fetches the player list again once the last fetch is a
day old. `refresh --watch` does so each day at a set time, while the other commands leave
the fetch to it, as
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
  When Sleeper does not give this week's lineups and points, which the chances rest on, every
  week counts in full too, and a line says so in place of the chances: "This league cuts the
  lowest score each week, but Sleeper did not give week 15's lineups and points, so the chance
  that a team is still in after it is not known, and each week after it counts in full." The
  draft and trade [reviews](#review) say so too, where they say how the worth today is measured.
  `playoffs`, which is nothing but those chances, ends with the error. The
  [digest](#weekly-digest) goes on and says that they could not be read.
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
  draft, it says "This team has no players." in place of that, as in any league. Once a
  league's season is over, `start-sit`, `alerts`, `matchups` and `playoffs` no longer say that,
  since Sleeper can show a team without players then. They say that the season is over, and
  `playoffs` who won the title where there are playoffs. A team that was cut is still told so
  there until Sleeper lists the league as complete.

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
  setting that the [backtest](Betting#backtest) fitted best for the usage model.
- **Games** is how many past games the projection rests on.

These figures are estimates. The [backtest](Betting#backtest) checks them against past seasons,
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
recent games do ([Backtest](Betting#backtest)). It knows nothing of snap counts or the opposing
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
  any week. An earlier game that still has no score does not change which week that is.
  The start/sit and waiver reasons say when a projection counts at least a point from an
  absent teammate, and when a start/sit call rests on it.
- **Blend.** The result is four parts model to one part baseline. Kickers, and the
  statistics the model leaves alone, such as fumbles, keep the baseline's figures.
- **What it leaves out.** A questionable player's teammates get nothing from him. It does
  not use player prop lines. The free odds plan returns the current ones, one game at a
  time, but checking them against past seasons needs past prop lines, which are on paid
  plans only and start in May 2023.

Its settings were fitted on the 2013 to 2019 seasons and on no later one. On the 2020 to
2026 seasons it missed by less than the baseline and its lineups scored more, which is why
it is the default (ROADMAP.md, Phase 7). `sportstools backtest --compare` scores it beside
the baseline on the same players and weeks: see [Backtest](Betting#backtest). Each source's +/-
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
  [backtest](Betting#backtest) found no link between them; the two team defences of one game are
  linked at -0.21 ([Team defences](#team-defences)), and a defender to his own team's defence
  at about +0.2 ([Individual defenders](#individual-defenders)). A call within 5 percentage
  points of 50% is a coin flip, and the report says so. The +/-
  figures hold the usage model's spread setting, 0.99, which the [backtest](Betting#backtest) of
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
- A player whose game has kicked off is locked where he is. A player on a bye, with no NFL
  team, or listed as out, doubtful, on injured reserve or suspended, is not started. Out and
  doubtful cover only the next week to be played, so in a later week he counts at his full
  projection, with a warning to check his status. A questionable
  player stays in the running, with a warning and the player to start if he sits, but his
  projection for the next game is cut by 11%: players listed questionable before kickoff
  scored that much below their projections when they played, in 2013-2019 and in
  2020-2026 alike, though that run may have left out the Rams' players to 2015, the
  Chargers' to 2016 and the Raiders' to 2019 (ROADMAP.md, Phase 7). About 1 in 3 of them
  sat. The sit chance is not taken off, because you can still start someone else once he
  is ruled inactive; on the 2020 to 2026 seasons the 11% cut gave better calls whether or
  not you check, and taking the sit chance off as well only helped when nobody checks. The
  reasons say how much was cut.
- A starter with no NFL team cannot score, so a bench player who fits his slot comes in for him,
  or the slot is left empty when nobody fits. One let go after his game this week is locked
  where he is: Sleeper's points for the week say that he played, when they are other than 0, and
  so do his statistics, once nflverse has them. Until then a player who scored exactly 0 cannot
  be told from one who did not play, so the report says to replace him. If he did play, there is
  nothing to change.
- One whom another NFL team signs after his game is locked too, even when that team still has to
  play this week: he counts for the points he has, and the second game adds nothing. His points in
  Sleeper, when they are other than 0, say that he played, until the second game kicks off. From
  then on they may be from either game, so he counts as any starter in the second one until
  nflverse has his statistics from the first, usually by the next day. A player on your bench who
  has played for another team this week is locked there in the same way.
- Once every game of the week has kicked off nobody can come in any more, so no change is
  listed, here, in `matchups` or in the [digest](#weekly-digest). A starter on a bye or with
  no NFL team is then left in his slot, and the report says why. While a game is still to
  come it says to take him out even when nobody on your bench can come in for him, since you
  could still pick up a free agent who plays in it.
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
  started, but the call says his status is out of date, so check it before kickoff. One on a
  bye has no game whatever his status, so the call says only that he is on a bye. The
  same warning shows when the list's age is not known, or when an older copy is used
  because a new one could not be had. Set `SPORTSTOOLS_STATUS_MAX_AGE_HOURS` in `.env` to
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
  only a warning, and so is one listed as out or doubtful when `--week` asks for a later week
  than the next to be played.
- Under each alert are the bench players who could take the slot: those whose position
  fits it, whose game is still to come, who have not played for another NFL team this week and
  who are not ruled out. It does not rank them.
  `start-sit` says which one to start, because that takes the projections.
- A starter whose game has kicked off is locked, so he is not checked. Once every game of
  the week has kicked off there is nothing left to fix, and the report says so.
- A starter whose NFL team let him go after his game is locked too, and Sleeper's points for
  the week say so, so he is not checked either, whether or not another team has signed him
  since. The alerts read no statistics, so one who played, scored exactly 0 and has a new team is
  checked as any player of that team, all week. A player let go before the week has 0 points, and
  so has one who played and scored nothing. Once a game of the week has kicked off, the alert on
  a starter with no NFL team and 0 points therefore says that "he will not score unless he has
  already played this week". If he has, there is nothing to change.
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
  notification still goes to it. While every device is refused, the Settings page marks the
  lineup alerts and the weekly digest, as
  [Hosting](Hosting#when-a-backup-or-a-watch-needs-a-look) says.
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
- HTTP 404 and 410 mean that the device's notifications have ended, as when it turned them
  off, so it is sent nothing more. When that leaves no device with them on, the Settings page
  marks the lineup alerts and the weekly digest, as
  [Hosting](Hosting#when-a-backup-or-a-watch-needs-a-look) says. Any other answer, as a 5xx or a
  406 with no `Retry-After`, and no answer, as when the push service cannot be reached or
  does not answer in time, is tried again: what another 4xx means is each push service's
  own, and some pass, so one taken as final could lose an alert a later try would get
  through.
- A device whose address or a key, as the store holds it, cannot be used, as in a damaged
  store, is sent nothing and is taken out of the store, and the others get theirs: "1 device
  had an address or a key that could not be used, so it is no longer sent to." When that
  leaves no device with them on, the Settings page marks the two as well. Turn them on again
  on that device to get them back.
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
   as above. The device is kept in the SQLite file described under [Backtest](Betting#backtest), so
   the service needs its data directory.

An Android phone gets them in Chrome, as tried on 2026-12-21. An iPhone or iPad gets them
only from the app added to the home screen, from iOS 16.4: install it as under
[Installing it](Web-App#installing-it) and turn them on from there. That has not been tried yet.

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
- When Sleeper does not give what a league's chances rest on, such as the week's lineups and
  points, the league's line says so in their place and keeps its changes and alerts: "Your
  chances could not be read from Sleeper." Where only the chance at the title is missing, as
  without the playoff bracket, it says "Your chance at the title could not be read from
  Sleeper." A team without players, such as one its league has cut, and one whose season is over
  have no such chance, so their lines say nothing of it. The other leagues' lines are whole. `matchups` and `playoffs`, which are nothing
  but those chances, end with the error. So does the digest when the lineups and points are
  missing of a league in or past its playoffs, since `start-sit` needs them there to know
  whether your team has a game.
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
  [Lineup alerts](#on-your-phone-before-each-round-of-kickoffs) says. What goes to the phone
  is shorter, as below, and is printed under the whole digest.

### What the notification says

A phone shows only part of a long notification, so the digest is sent in fewer words: one
short line for each league with something left to decide. A tap opens the whole digest in the
web app. The digest above is sent as:

```
Week 15: 1 change to make, 1 lineup alert
Synthetic League: 1 change (+9.9), win 7% → >99%, title 7%, 1 alert
```

- The figures are the whole digest's, from the same reports and rounded the same way: the
  changes and the points they gain, the chance to win with the lineup as set and, after the
  arrow, with the changes, the chance to win the title, and the lineup alerts. `round` stands
  in place of `win` in a playoff round over two weeks, or `win this week` in a best-ball
  league, whose chance is for this week alone. A guillotine league has `survive`, for the
  week's cut, and `last left`, for the chance to be the last team left. Chances that could not
  be read are "chances not read", or "title not read" for the chance at the title alone.
- **Left out of it** are the chance to reach the final, that you are in it, and why a lineup
  decides nothing. So is every league with nothing left to decide: one whose season is over,
  one that has cut your team, and one your team has no game in this week, unless it may still
  win the title. A team on a playoff bye keeps its line, "no game this week, title 56%", or
  "no game this week" alone where `playoffs` leaves the title chance out, and so does a
  best-ball league while your team has a game in it, "best ball, win 71%".
- When the injury statuses may be out of date, or the projections rest on last season's games,
  it starts by saying so in a few words.
- Beside the league's name a line is meant to take 60 characters or fewer. A usual one takes
  about 50, and one with every part at its longest a few over 60. A name over 24 characters is
  cut in the notification alone, with "…" at the end, or in the middle where two leagues would
  then read alike. How many lines of it a phone shows is up to the phone and its settings.
- The page a tap opens works the digest out again, so its figures may be newer than the
  notification's, and it says when that was. It has each league's part in the words above,
  under a link to the league. A notification sent before the page came still opens the Leagues
  page.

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
Synthetic League: 1 change (+9.9), win 7% → >99%, title 7%, 1 alert
Sent to 1 device.
The week 15 digest was sent at Sun Dec 20, 10:00 AM EST. The week is read again every 30 minutes.
```

- **Its lines have the notification as it was sent.** `sportstools digest` and the web app
  have the whole digest.
- **The digest rests on the news as it stands when it is sent:** the projections, and the
  injury statuses in Sleeper's player list, which is fetched at most once a day. News that
  comes later, such as a starter ruled out on the Saturday, reaches your phone through the
  lineup alerts before each round of kickoffs, from `alerts --watch`. Run both. Each also
  notifies your devices when the other has stopped, and the alerts' watch when a backup or
  another watch has, as
  [Hosting](Hosting#when-a-backup-or-a-watch-needs-a-look) describes.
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
- When Sleeper does not give what a league's chances rest on, it tries again in the same way,
  but only for the first half hour, and then sends the digest without them, as above. The
  digest goes once a week, and the chances may be back within minutes, but the changes it
  lists are of use only while there is time to make them. The page a tap opens has the chances
  once Sleeper gives them. How long it waits is Claude's choice.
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
  A device whose notifications have ended at its push service (HTTP 404 or 410), as when it
  turned them off, is taken out of the store, as is one whose address or a key there cannot
  be used. When that leaves no device with them on, the Settings page marks the lineup alerts
  and the weekly digest, as
  [Hosting](Hosting#when-a-backup-or-a-watch-needs-a-look) says.
  The line says what went to how many devices and why some did not, then "Tried again for 1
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
  it stands, the report says they may still change it, until every game of the week has
  kicked off.
- A starter whose game is over counts at his points in Sleeper. One whose game is on counts
  at his points so far and the share of his projection for the time left on the clock,
  taking a game to last three and a half hours and to score at an even rate. That is
  rough, so the report names those games and asks you to run it again once they end. A team
  defence's points so far hold what its points allowed so far score, which only falls as
  the game goes on, so its points so far and its projection count by the time gone and the
  time left.
- A starter whose NFL team let him go after his game this week counts at his points in
  Sleeper, like any starter whose game is over. So does one another team has signed since: a
  game that team still has to play adds nothing, as [`start-sit`](#startsit) has it.
- A starter on a bye, without an NFL team or ruled out counts as 0, as does a starter with
  no projection, such as a player with no past games. The report names each one without a projection,
  on either team. A questionable starter counts as if he plays, at his projection less
  the cut for being listed questionable, as in `start-sit`. For a hurt starter on a bye or without
  an NFL team, the end of his row gives the bye or the missing team as the reason, as `start-sit`
  and `alerts` do. His injury still shows beside his name.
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
  `start-sit` would set for each team, with today's injury statuses, of which Out and
  Doubtful cover only the next week to be played. When Sleeper pairs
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
- The [backtest](Betting#backtest) checks this chance to win against past seasons, on made-up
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
  today's injury statuses. Out and Doubtful cover only the next week to be played, so a
  player listed as either counts in full after it, and one on injured reserve does not. A week
  of a round that has been played counts at Sleeper's points.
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
  out, and the winner once the final is played, are still named. Until Sleeper names the
  teams on a bye in such a bracket, a team in none of its matches is told that it does not
  yet, since it may have one.
- Where the bracket names neither the teams of a later round nor where they come from, a
  team is told that it is out only once it has lost a match on the way to the title or is
  in none of them. A team still in, with a game to play, on a bye or after a win, gets no
  title chance, with the reason: in a league that re-seeds whose re-seeding cannot be
  followed, the one above, and in any other:

  ```
    Sleeper's bracket does not say who plays in its later rounds, so the chance to win the title is left out.
  ```

  The winner is still named once the final is played. The digest says the same.
  The bracket a team that is out sees leaves out a later match still to be played while it
  does not say who plays on both sides, and never shows it as a bye.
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
  `start-sit` would set from its roster as it is now, with today's injury statuses, of which
  Out and Doubtful cover only the next week to be played. The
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
  without an NFL team rides on nothing and is left out, as is a game that is over. So is one who
  has played this week for a team that let him go since, though his new team still has to play. A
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
  whatever its case, accents, punctuation or a suffix such as Jr. An NFL prop whose game is in
  your own words and names no team, such as `--event "Passing yards"`, is tied to the game
  through its player, when it kicks off that day. A prop on a name two starters share
  counts on its game alone. For a prop logged without `--player`,
  `bets player 3 "First Last"` names the player of bet 3.
- **A father and a son.** A suffix counts when two players whom it tells apart are in the bet's
  game, by the lineups or by the teams in Sleeper's player list. With "Pat Shooter" and "Pat
  Shooter Jr." both in the game, a prop or a parlay's leg is on the one it names, and one who
  starts nowhere is listed among the players in no lineup. So is a son in the bet's game whose
  father starts in another. A prop in your own words is on the one it names of everyone who plays
  that day. So name the son with his suffix: "Pat Shooter" is the father. A name that fits both
  alike is on neither, as a name with no suffix does a Jr. and a Sr., and "Pat Shooter Sr." does
  "Pat Shooter" and "Pat Shooter Jr."
- `--league`, `--week` and `--source baseline` work as for `matchups`.
- It shows what rides where and gives no advice on it. The output is real league and bet
  data, so it stays out of the repository.

## Waivers

`sportstools waivers` ranks up to five free agents worth picking up in each league, as moves
you can make together. Where the roster is full, each comes with the player to drop for him, or
to move to an open reserve spot. With made-up players:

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
- **A starter who has played this week** is locked in his slot, as in `start-sit`, so no pickup
  counts there until next week. One his NFL team let go after his game is locked too, whether or
  not another team has signed him since, as his points in Sleeper say that he has played.
- **Only weeks that may bring your team first, second or third place count**, in every league
  with playoffs. That is the owner's rule, of 2026-12-31: those three places are paid, and the
  others are not. [`values`](#player-values) and [`trade`](#trade-analyzer) go by it too, and
  say what it leaves out in words of their own.
  - A week of the playoffs counts in full when your team may play in it, as far as is known, a
    match on the way to the title or the game for third place, however unlikely your team is to
    get there.
  - A bye counts nothing. A line above the moves says so, "Your team has no game in week 15 of the
    league's playoffs, so a move's points then are not counted.", and the title names the weeks
    that are left.
  - A game for fifth place, or among the teams that missed the playoffs, counts nothing either. A
    team that loses in the round before the final still has the game for third place, if the
    league plays one.
  - Before the playoffs every week counts until your team can no longer make them on wins: until as
    many other teams as there are places already have more wins than yours can reach by winning
    every game left, those against the median included, with a tie as half a win. A team that is
    only unlikely to make them is not out. One that is out is out whichever later week you look at.
    In a league with divisions, or whose bracket does not follow its standings, that is not worked
    out.
  - When no week left counts, the report says why, "Your team can no longer play for first, second
    or third place" or "Your team can no longer make the playoffs", and suggests no move. In a
    dynasty league it lists stashes for the seasons to come instead, by the same rules as in one
    renewed for the next season (below): up to five, each adding at least 60 points after this
    season, with no bid. A player whose game this week has started is not the drop for one, and
    when that leaves nobody to drop, the report says so.
  - Your team's games come from Sleeper's bracket and this week's matchups. Once every game of a
    round is over, the points decide who is left, before Sleeper moves on to the next week, with
    the commissioner's correction where there is one. After a tie both teams count as still in.
    Where the bracket does not say who plays in a later round, a team that is still in counts every
    round from the first that names it. Where the bracket cannot be read, every week counts but
    this one when Sleeper lists no game for your team in it.
  - The start/sit calls, the alerts, the matchups, the playoffs and the digest do not go by this
    rule, so a game for fifth place still gets its start/sit calls. Nor do the draft board and
    [the reviews'](#review) worth today, which count every week up to the league's last.
- **The drop** is the player whose loss costs your lineup least over those weeks. With an
  open roster spot nobody is dropped. A player with no projection and one ruled out by
  injury are never suggested as the drop. Nor is one whose game has started, as he is locked,
  except for a pickup whose own game this week has started too. Such a pickup is on waivers until
  your league's clear day, often early on the Wednesday after the week's games, when nobody is
  locked. So his move is a claim for then, the drop is made then as well, and the move counts from
  next week on, for both of them. Its reasons say so, and a move below it is counted with that
  drop still on your team this week.
- **An open reserve spot comes before a drop.** A player who could be on reserve, and sits on
  your bench or in your lineup, fills a roster spot. When your league has a reserve spot free,
  moving him there makes room for a pickup. So once your open roster spots are used, a move
  names him in place of a drop, "Add Wire Wonder (WR, DET), move Hurt Runner (RB, SEA) [IR] to
  reserve first", and its reasons say that nobody has to be dropped. Move him before you claim:
  Sleeper's help page "Why was my waiver claim invalid?" says that a claim with no room on your
  roster and no drop does not go through.
  - It counts the players Sleeper lists as IR or PUP (physically unable to perform). Sleeper's
    help page "Injury Statuses and IR Eligibility" says that a player listed PUP is
    "automatically eligible for IR", and the league settings its help pages show have none for
    either.
  - It counts a player listed Out, Doubtful, suspended (Sus), as a holdout (DNR) or NA only where
    your league lets him on reserve. Each has a switch of its own in the league's settings. Where
    Sleeper does not send one, nobody moves by it. A player listed for COVID (COV) does not count.
  - He stays on your team, so nothing is taken off the move's points for him, and he is not the
    drop for a move below. Moving him costs your lineup nothing, since he is ruled out this week
    already. From next week on, your lineups count a player listed Out or Doubtful as playing
    again, one on injured reserve from the week he may be back (below), and one with any other of
    these statuses as out for the season. That is while he is on your bench or in your lineup.
    On your reserve list the tool counts a player on injured reserve the same way, and one who is
    fit, or listed Out or Doubtful, in full from the next week, as on the bench. Anyone else there
    counts in no week.
  - The spot is only borrowed. Once he no longer qualifies he has to come off reserve, and
    somebody else has to go then: Sleeper's help page "How does Injured Reserve (IR) work?" says
    that a team with a player on reserve who is no longer eligible cannot add, claim or adjust
    its roster. For a player on injured reserve whose return is counted (below), that is counted:
    once he may be back he takes a roster spot, and the player whose loss costs your lineups least
    goes then, at the chance that he is back. For a player listed Out or Doubtful it is counted
    from the next week in full. For anyone else nothing is counted for that later drop, and the
    move says so.
  - When a player on your reserve list no longer qualifies by Sleeper's player list, a line names
    him and says that your roster is locked, and no move uses a reserve spot. It stands above the
    moves, or beside "No move this week", which the lock itself can bring about. He qualifies as
    IR or PUP, and with any of the other statuses, COVID (COV) among them, unless Sleeper sends
    your league's setting for it as off. One that it does not send does not show that he may not
    stay.
  - The line says that your roster will lock when only an Out or Doubtful tag lets him stay and it
    should be gone before you can claim somebody on the list: on a Tuesday, when the tag is last
    week's, and before that once a pickup on the list has played this week. It says the same of a
    player whom one of the moves sends to reserve, since the claim for another can come after his
    tag has gone. Take him off reserve before that claim runs. The line names the Wednesday for a
    player listed Out alone.
  - The roster spot that a player who no longer qualifies takes when he comes off reserve is
    counted from the next week where he is fit or listed Out or Doubtful, and the line says so.
    For anyone else it is not, and the line says that too, so a move below it can still say that
    you have an open one.
  - Before that was counted, a pickup that borrowed the spot of a player listed Out or Doubtful
    often looked better than it was. In nflverse's injury reports for 2021 to 2025, over players
    at 4 or more PPR points a game, the spot was gone by the team's next game for 50% of those
    listed Out and 66% of those listed Doubtful, and for none on injured reserve. How long it
    lasts for the others was not measured.
  - An Out or Doubtful tag is for one week. Sleeper's help page says that an Out tag goes "early
    Wednesday morning" once its week is over, unless he has been ruled out for his next game too,
    and that a player keeps it through a bye that comes next. So once a week's games are over,
    its tags no longer make room, except for a player whose team has the bye. A tag is taken as
    the next week's once the player list has been fetched after 9 AM Eastern on the Wednesday
    that week starts. That rule is Claude's choice: the page gives no hour or time zone, and does
    not say when a Doubtful tag goes. When the tag of a suspended player, a holdout or a player
    listed NA goes is not known, so those are not held to a week.
  - Until the week's last game is over its tags do make room, but only for a pickup who has not
    played yet. Sleeper's help page "Waivers for Regular Season & Playoffs" says that a player is
    locked at his kickoff and stays on waivers until the league's clear day, in its example after
    midnight on Wednesday in Pacific time. The tag should be gone about then, so a move for him
    names a drop unless there is other room, or the tag lasts through a bye. That drop can be a
    player whose own game has started, as the claim runs once nobody is locked. A pickup whose
    own team has a bye this week is taken to be free to add at once, so he does use the spot,
    though he first plays after the tag should have gone. That rule is Claude's choice too.
  - That is for a league that holds those who have played until a clear day and has no waivers on
    the other days. Sleeper's help page "After Game Waivers & Custom Daily Waivers" says that a
    league can turn the first off and the second on. The tool does not read which yours does.
  - On your team's bye in the league's playoffs, a pickup is for the first week after it that
    counts. So an Out or Doubtful tag makes room only if it still holds in that week, as when the
    player's own NFL team has its bye then. Otherwise the move names a drop, unless there is
    other room. The same goes for the week before your bye once its games are over and Sleeper's
    standings have the results, which is when the tool knows of the bye. The line that your
    roster will lock goes by this week, as at any other time. So during the bye it is there while
    the player list still has last week's tags, and again once a pickup on the list has played or
    the week's games are over.
  - A claim that waits for Wednesday can come after the tag has gone all the same, and the roster
    is locked then. So a move by an Out tag that covers this week alone says that the spot is
    often gone early on that Wednesday. Look at his status again before the claim runs.
  - A team over its roster limit has room only once enough of these players have moved to bring
    it under, so the first move that uses them names each one it takes. With too few of them for
    that, each move names a drop as before, and does not say that the team is over its limit. For
    a pickup who has played, a player with a tag for this week alone does not count towards
    enough, so his move can be a plain drop above one that names them all. Sleeper's help page
    "Can a team go over the roster limit?" says that such a team cannot add free agents. So get
    down to the limit first: move the players who can go to reserve, and drop others if that is
    not enough.
  - With more of them than free reserve spots, those whose spot should last longest go first
    during the season: IR and PUP, then suspended, DNR and NA, then Out, then Doubtful, with
    those whose Out or Doubtful tag lasts through a bye ahead of those whose tag does not. Within
    each of those, and between seasons among them all, a dynasty league's go by what they are
    worth after this season: first those with no value counted, since between seasons they are
    never the drop, and then the ones worth most. In any other league the first by name go first.
    That order is Claude's choice.
  - A starter whose game this week has kicked off is not moved, since he is locked in your
    lineup and Sleeper's help pages do not say whether he can be. A bench player who has played
    is not moved either where your league locks its bench. Sleeper sends a setting for that,
    `bench_lock`, which its API's documentation does not name, and no league with it on has been
    seen. A search result's extract of a fantasy site's page, which could not be opened, says that
    the setting "Locked Bench Players" keeps a bench player from being dropped once his game has
    started. That it keeps him from going to reserve as well is Claude's reading.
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
  what is left after that week is worth nothing. A move that adds nothing this season, as a
  stash can, gets a bid of $1. Sleeper's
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
  on your roster worth least, and open roster spots are filled first, then those that a move to
  an open reserve spot makes, as during the season. A player listed Out or Doubtful makes none
  here, since his tag covers one week and none of those seasons. Each move has to add at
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
- **Your own players on injured reserve** count the same way, from the first week each may
  play, at his projection times the chance that he is back by then, whether he is on your
  bench, in your lineup or on your reserve list. One on the reserve list joins your bench in
  each week he may be back in, and takes a roster spot then: once more of them may be back than
  you have open roster spots, the player whose loss costs your lineups least goes, who can be the
  one just back, counted each week at the chance that he is still on your roster. So a pickup who
  fills your last open spot can add less, and a move says so when it does.
- **A player on your reserve list who is fit, or listed Out or Doubtful,** counts in full from
  the next week, as he would on your bench, and takes a roster spot then in the same way. Anyone
  else on the reserve list, suspended, a holdout, listed NA or PUP, or on injured reserve without
  the week he went on it, counts in no week.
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
expected to score over the same weeks. This week is left out for a player whose game in it has
kicked off, and so are weeks that can no longer bring your team first, second or third place
(both below). With made-up players and `--top 4`, in a league of two teams whose QB and
SUPER_FLEX slots start every quarterback there is:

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
   4. Sore Catcher (WR, BUF) [Out]               45.8   +38.9   2 wk  free agent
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
- **Only weeks that may bring your team first, second or third place count**, by
  [the rule `waivers` goes by](#waivers), so the same player can be worth more or less to
  another team in the league.
  - On a bye in the league's playoffs the first line names the weeks that count, and the next
    says what is left out: "Your team has no game in week 15 of the league's playoffs, so
    nobody's points then are counted, and a value is what a player is worth to you."
  - Once no week left counts, there are no values in a league that is not a dynasty league, and
    the reason stands in their place: "Your team can no longer play for first, second or third
    place, so nothing is left this season for a player to be worth." A team out before the
    playoffs is told that it "can no longer make the playoffs".
  - In a dynasty league the values are then those of the later seasons alone, laid out as
    [between seasons](#between-seasons): "Values for the seasons from 2027 on, with 8 teams.
    Your team can no longer play for first, second or third place, so nothing of 2026 counts."
    `Per game` is what a player is projected to score in a game he plays, on average over the
    weeks left.
  - `Later` is the same whichever weeks count.
- **Only the weeks to come count, this one until a player's own game kicks off.** What he scores
  this week goes to the team that has him now, so from his kickoff on it is no part of what he is
  worth to another.
  - Once a game of the week has kicked off a line under the first says so: "Week 15 counts only for
    players whose game has not kicked off. One who has played is set against the replacement player
    over the weeks after it."
  - So a starter worth 12.0 over the two weeks after this one shows +12.0 from his kickoff on,
    whether he plays on Thursday or on Sunday.
  - A player yet to play is set against the replacement level from before the week's first
    kickoff, so his value holds until he plays, whoever has played before him. The level's line
    then says that it is the one "for players yet to play".
  - A player his NFL team let go after his game this week, and another signed since, has played it
    too, as his points in Sleeper say. Those are read only where a player on a team in the league
    may be one.
  - Once every game of the week has kicked off it counts for nobody, and the first line names the
    weeks after it. In the league's last week nothing is then left this season. A dynasty league's
    values are those of the later seasons alone, as below, and any other league has the reason in
    their place: "Your team has no game left to kick off, so nothing is left this season for a
    player to be worth."
  - His points a game still take the week in, so `Later` does not change as the week goes by.
  - The draft board and the reviews' worth today go by the same rule.
- **Plays** is how many of the weeks counted he is expected to play. A week in which his NFL team
  has a bye, or this week when he is ruled out as out or doubtful or his game has kicked off, counts
  nothing, and he counts in full in the later weeks.
- **A player who is ruled out** is set against the replacement player only from the first week he
  may play, since a team starts somebody else until then. So his value is not his points less the
  level shown, and for a player who sits this week out it does not change when his NFL team plays.
  - Above, Sore Catcher misses week 15. The replacement player scores 10.3 over the three weeks and
    6.9 over the last two, so he is worth 45.8 less 6.9, which is 38.9.
  - When he is ruled out of every week left, he shows +0.0 and "0 wk".
  - A bye is not treated so, for a fit player or for one listed out or doubtful: the replacement
    player has one too, so the level counts that week. For a player on injured reserve, a bye before
    the next week he may play is left out with the other weeks he misses.
- **A player on injured reserve**, rostered or a free agent, counts as the waiver wire counts
  a free agent on it: from the first week he may play, each week at his projection times the
  chance that he has come back by then, as [`waivers`](#waivers) says. He is shown as
  `Sore Catcher (WR, BUF) [IR, week 15: 38%]`: he may play from week 15, with a 38% chance
  to be back by the last week shown, and Plays counts the weeks he may play. The replacement
  player counts in full from week 15 on, whatever that chance, so even a good player can show a
  value below zero. His later seasons go by his projection in full. One whom the weekly rosters do
  not show going on injured reserve this season, and the other statuses that rule a player out,
  count nothing in any week. The trade analyzer shows his value the same way, and its lineups count
  a player on injured reserve on either team as `waivers` does.
- A team defence has no age, so in a dynasty league it counts this season only. An individual
  defender has one, so his value follows his position's age curve.
- Outside a dynasty league the values cover this season only, so in a keeper league a
  player can be worth more than he shows.

`--top N` lists that many of each league's most valuable players (20 by default), or every
player with a value when the league has fewer. The [trade analyzer](#trade-analyzer) shows
the same values beside what a trade does to each team's lineups, and the
[web app](Web-App#web-app)'s league page has a Values tab with what this command prints.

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

This season's value goes as the league's last week ends, or before that once no week left
[counts for your team](#player-values), which moves none of the later values. They can move as the
last week ends: that week's games are counted, and its opponent, betting line and injured
teammates are no longer in a player's points a game. In a league whose playoffs end before week
17, they move again as each week after that ends, up to week 17, since its games are counted
too. They move again at the next season's week 1: week 18's games count again from then on, and
everyone is a year older.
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
you get with `--get`, by name, a part of a name or Sleeper id. Accents, stops and dashes can be
left out, so "Jose Sample" finds "José Sample", and a name that fits two players asks which one.
A name that holds what you typed just as it is goes first: with a "Jose Sample Jr." on the same
team, "Jose Sample" is him. The report names the players it took.
The players you get must all be on one team, which is the other side of the trade. In a dynasty
league either side can give [rookie picks](#naming-a-rookie-pick) too. It looks at one league, so
pass `--league` if you have more than one. With made-up players:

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
- **Each team counts its own weeks**, those that may still bring it first, second or third
  place, by [the rule `waivers` goes by](#waivers), in its points, its drops and its pickups.
  - For a team on a bye in the league's playoffs a line under the players says what is left out:
    "Rival Manager has no game in week 15 of the league's playoffs, so nothing the trade does then
    counts for them."
  - Once no week left counts for your team, a trade gets no verdict in a league that is not a
    dynasty league. The reason stands in its place: "Your team can no longer play for first,
    second or third place, so what a trade adds this season is not counted, and it gets no
    verdict." When it is the other team that is out, yours still gets its verdict, and theirs has
    "nothing that counts".
  - In a dynasty league a team that is out, yours or the other, is judged as between seasons
    (below), on what the players and any rookie picks are worth after this season, while the
    other still counts its own weeks. Its drop is never a player whose game this week has
    started.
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
- **Reserve and taxi.** A player on either list counts in no lineup, but for one on injured
  reserve who may be back: on either team he counts from the first week he may play, at his
  projection times the chance that he is back, and takes a roster spot once back, as
  [`waivers`](#waivers) counts him. So does one on a reserve list who is fit, or listed Out or
  Doubtful, in full from the next week. One who changes hands goes on the same list at his new team
  if it has room there, and on its bench if not.
- **A player who has played this week** moves the trade to next week, because which team
  his points this week go to is not known here. Any other starter who has played, on either team,
  is locked in his slot this week, so nobody the trade brings counts there. Both go for a player
  his NFL team let go after his game too, whether or not another team has signed him since, as his
  points in Sleeper say that he has played.
- **Value** is each player's value above a replacement player, from `sportstools values`:
  what he is worth to any team in the league, whatever its roster. The points above are
  what the players are worth to these two teams, which is why the two can differ. This week counts
  in a value [until the player's game kicks off](#player-values), and not after: once every game of
  the league's last week has, a value this season is 0.0. One who is ruled out is set against the
  replacement player only from the first week he may play. Where a week left counts nothing for
  your team, and in a [guillotine league](#guillotine-leagues), where a value counts your team's
  chance to still be in each week, it is what he is worth to your team, as `values` gives it, and
  the notes say so.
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
| `2027 1st from Rival Manager` | The one that began with that team, by its name or a part of it, with its accents or without: needed for one from another team where the team holds more than one of the round |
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

The [web app](Web-App#web-app)'s league page has a Trade tab that looks at a trade the same way,
with the players and picks chosen from both teams.

The output holds your real league data, so it should not be committed or posted anywhere.

## Draft assistant

`sportstools draft` follows each of your leagues' drafts that are not over, snake and linear,
full drafts and a dynasty league's rookie drafts alike. For each it shows how many picks have
been made, who is on the clock, your next pick and how many picks away it is, your picks so
far, the latest picks, and the best players still there. Before the season begins they are
ranked by [a forecast of it](#the-forecast-before-a-season), rookies included, and after that by
the league's values as `sportstools values` gives them, but with every week up to the league's last
counted, and with the forecast for
[a player who has no game to go by yet](#a-draft-on-the-first-weekend).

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
- **The values, once the season has begun.** The same figures as `sportstools values`, but with
  every week up to the league's last counted, whether or not it can still bring your team a
  place that counts. A player with no game this season or last, such as a rookie, has none there.
  He is [ranked by the forecast](#a-draft-on-the-first-weekend) until his NFL team's first game is
  in the statistics, and after that he is counted and not ranked until he plays. A player who
  cannot play again this season, and is worth nothing after it, is listed last, though his value
  is +0.0 and those of many others are below zero.
- **Adds.** What your best lineup gains with a player over the weeks the values count, from the
  players you have already: your roster and your picks in this draft. A slot nobody of yours
  can fill counts as one a replacement player fills, so the first player at a position adds his
  whole value, and one who would only sit on your bench adds nothing. Bench players count
  nothing as cover.
- **`--watch`** prints a draft again each time a pick is made or traded, or its status
  changes, and stops once every draft it follows is over, or when you press Ctrl+C. A failed
  read is tried again at the next look.
  - The values are worked out when it starts, and again once a game of the week has kicked off,
    since this week counts for a player [until his own game does](#player-values). The draft is
    printed again then if a figure listed has changed. When they cannot be worked out again just
    then, the watch says so, goes on showing the picks with the values it has, and tries again at
    each look.
  - Before the season the forecast holds until the first game kicks off, and the league's own
    values take its place then, but for the players who have no game to go by yet.
  - The rosters are read again with the values, so a trade of players during a draft shows from
    the next kickoff on, or when you start the watch again.
  - It counts from the week it was started in. Start it again once Sleeper has moved on to the
    next week.
- **In the web app** the [Draft page](Web-App#web-app) shows the same for every league, and reads each
  draft again as `--watch` does for as long as it is on your screen.

Left out so far:

- Rookie kickers and defenders, whom the forecast does not cover: they are only counted.
- Once the season has begun and his NFL team has played, a rookie, or a veteran who missed the
  season before, until he plays himself. How many there are is said under the list.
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

### A draft on the first weekend

Some leagues draft between the season's first game, on a Thursday, and the Sunday. By then the
board goes by the league's values, which rest on games, and a rookie or a player who missed the
season before has none. So the forecast goes on ranking such a player, among the others, until the
statistics have his NFL team's first game. With made-up players, in a league of two teams that
drafts on the Friday:

```
  A player marked as a rookie or [forecast] has no game to go by yet, so his figures come from the preseason forecast.

      Best still there                                   Points   Value  Plays    Adds
   1. Sore Catcher (WR, BUF)                              294.5  +294.5  15 wk  +294.5
   2. Ann Sample (RB, SEA) [rookie, NFL pick 1]           275.1  +275.1  16 wk  +275.1
```

- **Who.** A quarterback, running back, receiver or tight end with an NFL team and no game in the
  statistics of this season or last. A rookie is marked with his NFL pick, and anyone else with
  `[forecast]`. Everybody else's figures are those `sportstools values` gives with every week
  counted.
- **Until when.** From the Friday on, the rookies of the two teams that played on Thursday go by
  their own game, as soon as it is in the statistics. One who did not play in it is no longer
  ranked, and is counted under the list. Once the statistics have week 1 this goes for everyone,
  but for the players of a team whose first game was put off.
- **His points.** The values count a player as if he played every game he is not ruled out of,
  and the forecast is in points a game his team plays, the ones he misses among them. So it is
  divided by the share of their team's games that players at his position and age play, 77% to
  86%. Ann Sample is forecast 14.4 points for each game of the team's. Running backs of that age
  play 84% of them, so it is 17.2 in each of the 16 weeks. The share was measured on players who
  had played the season before. If rookies, or players back from a season out, miss more games
  than they do, their points here are a little low.
- **Hurt.** One who is ruled out loses the weeks he misses, as anyone else there does, and not the
  54% or 29% the forecast goes by before the season.
- **The replacement level** is found without these players, so that nobody else's figures change.
  It is a little low for that in a league that would start some of them.
- **`Later`** in a dynasty league is worked out as it is for everyone else there, from the age
  curves, over every season he is expected to play. Before the season it covers five.
- The forecast reads the statistics of the last three seasons and the table of NFL picks. They are
  kept for six hours, and are read after the first kickoff only while there is such a player.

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
  the percentages by. The [backtest](Betting#backtest) checks them on thousands.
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
  have played. The draft, trade and waiver reviews and the [backtest](Betting#backtest) wait the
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
  of this season, with every week up to the league's last counted whether or not your team can
  still play for a place, and in a dynasty league for the seasons after it too, and a pick still to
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
