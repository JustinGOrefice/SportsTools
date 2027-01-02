# Roadmap

SportsTools is a personal fantasy football and sports betting assistant. It reads the owner's
Sleeper leagues and recommends who to start, who to sit and who to pick up, each with a
confidence figure. It also works out the best use of FanDuel, DraftKings and BetMGM
promotions and finds bets priced better than the market. It runs from the command line and
as one web app that installs on a phone.

## What's next

The short answer to what to work on, checked against the open issues on 2026-12-31. "Open
issues" below has the detail. A pull request that finishes, adds or unblocks an item here
changes this list too.

**Ready to build.** Nothing is left of what the owner chose for Fanatics on 2027-01-01
([#519](https://github.com/JustinGOrefice/SportsTools/issues/519); "A price typed in" in Phase 6).
Nothing is left of the issues filed on 2026-12-28 from a sweep of this file, the code and past
pull requests. Issues filed since 2026-12-31 that are still open are not sorted into these lists
yet.

**Needs the owner first**

| Item | What is needed |
|------|----------------|
| Sleeper's written answer on reading its documented API ([#11](https://github.com/JustinGOrefice/SportsTools/issues/11)) | An email to Sleeper, which the owner has a draft of. Its terms ask for written consent and do not say whether the API documentation is that. Reading goes on meanwhile, as the owner chose on 2026-12-27. "Read again on 2026-12-27" under "Phase 0 findings" has what was found and what follows a refusal |
| Where others draft players, on the draft board ([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)) | Written permission from Fantasy Football Calculator or MyFantasyLeague, whose terms bar reading their figures by a program or keeping them without it. The owner has a draft of an email to each. Then a column of its own first, and part of the ranking only if a check on past seasons says that it helps |
| The daily fantasy lineup optimizer ([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)) | Whether the reading of Pennsylvania's and the sites' rules on 2026-12-26 is accepted. It is a comment on [#11](https://github.com/JustinGOrefice/SportsTools/issues/11), and leaves DraftKings' rule on third-party tools open |
| Yahoo leagues ([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)) | Whether to apply for access. The reading of Yahoo's terms on 2026-12-26, a comment on that issue, found that they bar use in connection with gambling and ask for Yahoo's logo |
| More sportsbooks ([#519](https://github.com/JustinGOrefice/SportsTools/issues/519)) | Which book comes after Fanatics, if any, and which take the three places in the fair chance that the free plan probably leaves empty |
| A league's own page and the start/sit page on a phone, and the app on an iPhone ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)) | A look by the owner, on the devices |

**Waiting for a date or an event**

| When | What |
|------|------|
| After week 18, about 2027-01-12 | Fit the usage model's settings again with the script kept for it, and look at what Sleeper's public state gives ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) |
| With that fit | Put right the two reasons the chance to win a matchup runs a little high, as the owner chose on 2026-12-27: a usage decay of the receivers' own, and spreads that run between the five-point steps. The code for both was built on 2026-12-28 (#356) and is not in use, and a trial run gives a first idea of the figures ([#336](https://github.com/JustinGOrefice/SportsTools/issues/336); Phase 7, "Fitting the usage model's settings again") |
| After week 18 too | Fit the rookie picks, the age curves, the kickers' spread (`scripts/kicker_spread.py`) and the draft board's forecast (`scripts/draft_forecast.py`) again with the 2026 season ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)). The owner moved this up from February on 2026-12-31. With it, as the owner chose that day, try counting each yearly step of the age curves by the games played, both the growth and the games, at every position, since quarterbacks' later values run low with two quarterback slots. Take it only if it brings that league closer and misses by more, beyond chance, in neither size of league ([#403](https://github.com/JustinGOrefice/SportsTools/issues/403); "Player values") |
| When a dynasty league is renewed | Check whether adds are open before its draft has a date ([#293](https://github.com/JustinGOrefice/SportsTools/issues/293)) |
| When the 2027 schedule is out | Try week 1 on it ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) |
| August 2027 | "The yearly re-read" of terms, licences and rules |
| The next time an SGP+ or SGPx is built for a boost | See that the app shows the boost on one with three legs from two games. The tool counts every leg, as the owner chose on 2026-12-28, and no rule that could be read says so ("SGP+ and SGPx" in Phase 5) |
| When enough bonus bets are logged | Count a bonus bet at what the owner's own were worth at the close, in place of the 70%, saying how many bets it rests on. Enough is at least 20 settled ones that have that worth, with a margin of 5 points or less, as the owner chose on 2026-12-28 ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83); Phase 6) |
| The next time King of the Court runs, most likely on a Tuesday | Look at the terms past the eighth, which the owner's copy stops at, for a maximum bet and how the pool is split; and keep what each backer was paid, to work out again how many people enter ([#190](https://github.com/JustinGOrefice/SportsTools/issues/190); "King of the Court" in Phase 5) |

**Parked by the owner:** week 1's betting lines
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)), built in part on the branch
`feat/week-one-lines` with no pull request; prop lines as projection input
([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)); and what needs paid data
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188),
[#189](https://github.com/JustinGOrefice/SportsTools/issues/189)).

## Status

**On 2026-12-26:** Phases 0 to 3 and 5 to 7 are done, and 4 and 8 are in progress.
Phases 2 to 7 each have a first version built and merged: the projections and the
start/sit engine, the waiver targets, the web app, installed on a phone over https, the
odds client and the promotion maximizer, the smart bets and the bet log, and the backtest
with a second projection source beside the baseline. The performance review, which is
outside the numbered phases, grades the owner's lineups, draft picks, trades and waiver
moves, on the command line, on the web app's Review page and, with `review --html`, as one
page. Phases 2, 3, 6 and 7 are marked done because their issues closed as complete. What
each section below still lists as left is mostly running what is built. The Sleeper
commands, the backtest and the performance review have been run on real data. On
2026-12-11 so were `start-sit`, `waivers`, `alerts`, `matchups`, `playoffs`, `exposure`
and `smart-bets`; the bet log, with the owner's bankroll rules and a first real bet,
settled that night; the web app, in Chrome on a computer and
installed on an Android phone; and `promos`, with the example promotions and then with the
owner's own. Still to come are a look at the start/sit page and a league's own page on a
phone, the app on an iPhone, and a closing price. Four of the extras are built: lineup
alerts, the chance to win a week's matchup, which since 2026-12-12 covers a playoff round
of two weeks as a whole, the exposure view and, since 2026-12-19, the trade analyzer, all
four in the web app as well. The chances to make each league's playoffs and to win its
title follow the second, on the command line and in the web app. The web app has a login
since 2026-12-19 ([#68](https://github.com/JustinGOrefice/SportsTools/issues/68)), which
it asks for whenever it listens beyond the owner's computer. Hosting on NoNews's server,
where only the owner's devices can reach it, is deployed since 2026-12-20
([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)), with nightly backups
copied off the server ([#182](https://github.com/JustinGOrefice/SportsTools/issues/182)).
The jobs that waited for the server were built on 2026-12-21, as services beside the web
app's. `bets close --watch` reads closing prices near each kickoff there, as it has on the
owner's computer since 2026-12-18
([#183](https://github.com/JustinGOrefice/SportsTools/issues/183)). The lineup alerts go
by web push before each round of kickoffs to each device with notifications on, and that
evening a test reached the owner's Android phone. The weekly digest goes the same way
before each week's first game. It was tried with made-up leagues and a stand-in push
service, and on the server the digest watch recorded week 16's as sent on 2026-12-24
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6), Phase 4). Since 2026-12-31 the
notification is a short line for each league, and a tap on it opens the whole digest in the app
([#388](https://github.com/JustinGOrefice/SportsTools/issues/388)). The
player list's daily fetch, `refresh --watch`, was built on 2026-12-21 (#209). Of the other
extras, the draft assistant is built and the rest are not. Merged on 2026-12-22 and
2026-12-23: a bet logged by mistake can be removed, and a settled bet's result changed,
from the Bets page and the command line, each keeping the earlier row in the log's
history; the lineup alerts and the digest send a notification again to a device whose push
service could not take it, and the alerts with no game reach a device turned on mid-week;
the promotions value Early Win on NBA moneylines
([#189](https://github.com/JustinGOrefice/SportsTools/issues/189)) and list same-game
parlays of college basketball and college football games
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)); and CI runs the tests
on Windows too. A bet's details can be corrected as well, from the Bets page and the command
line, and matching a bet to its game or naming its player keeps the earlier row too. All but
that CI job is on the server since 2026-12-23, and the work listed below, merged from #231 to
#315, since 2026-12-26 (Phase 4). Merged later on 2026-12-23: every weekly command, page
and watch says when the regular season is over and points to its review, a new season loads
before it has any statistics, on opening night too, and a dynasty league's values and trades
go on between seasons
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)); a bonus bet's closing
line gives its worth, and an open parlay counts toward the maximum stake of its legs' games
([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)); a dynasty league's
rookie picks count in its values and its trades
([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)); `waivers` says
that a league is over once its playoffs are, with only stashes for later seasons in a dynasty
league ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)); the
review of the waiver moves shows what each claim in the league went for
([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)); the promotions list
same-game parlays of NBA games, with a spread only beside the total it leans to, and two
kinds of college parlay they left out before
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)); and a bet the promotions
recommend can be logged from their page
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). Merged on 2026-12-24 and
2026-12-25: the waiver targets count a player's worth as cover for an injury, a kicker's
too, with two players missing the same week, check the first two moves as a pair, and
compare each bid with the league's claims this season, and the trade analyzer counts the
cover as well; the matchups play the game against the median, and best-ball leagues
([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)); the draft and trade reviews
show what the players and picks are worth today, and the draft review sets that against draft
day; the next draft's rookie picks fall by the standings, a drafted rookie counts his pick
until he plays, and a pick is found by the name it is listed under
([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)); `waivers`
follows Sleeper's rules for the offseason once a championship is over, in place of the
stashes above ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)), and the
moved teams' old names are read; the alerts, the digest and Send a test send a device nothing
while its push service asks to wait, and a main line's fix keeps its closing price
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)); and the bet log refuses odds
past -100,000 or +100,000
([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)). "Open issues"
has what is left on each open issue.

Merged later on 2026-12-25 and early on 2026-12-26: the waiver targets' cover counts any number
of players missing the same week
([#270](https://github.com/JustinGOrefice/SportsTools/issues/270)); week 18 counts only where a
league's playoffs reach it, and the reviews grade no week after a league's last
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)); a league Sleeper lists as
complete early is over in every weekly command and watch
([#291](https://github.com/JustinGOrefice/SportsTools/issues/291)); the check before a renewed
league's draft covers keeper leagues
([#292](https://github.com/JustinGOrefice/SportsTools/issues/292)), and a draft with no date
leaves the moves listed ([#293](https://github.com/JustinGOrefice/SportsTools/issues/293));
guillotine leagues count only the weeks they have left, with the chances to survive each week's
cut and to be the last team left, best-ball ones too, and each later week at the chance the
team is still in ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290)); in the
reviews a player let go after a week's games keeps that week
([#308](https://github.com/JustinGOrefice/SportsTools/issues/308)), and a move or a week with
no time counts each week once
([#312](https://github.com/JustinGOrefice/SportsTools/issues/312)); the waiver review counts no
claim settled after a league's last game
([#296](https://github.com/JustinGOrefice/SportsTools/issues/296)), and reads who was free from
what came after each move ([#314](https://github.com/JustinGOrefice/SportsTools/issues/314));
the trade analyzer never hangs on a team that lists a player twice
([#309](https://github.com/JustinGOrefice/SportsTools/issues/309)); the watches keep the end of
a push service's wait, not their next try
([#295](https://github.com/JustinGOrefice/SportsTools/issues/295)); and the full-point spread
setting stays at 1.03, as the owner chose, after a test on seasons it was not fitted on
([#294](https://github.com/JustinGOrefice/SportsTools/issues/294)).

Merged later on 2026-12-26: a player on injured reserve counts in the values from the week he may
return ([#320](https://github.com/JustinGOrefice/SportsTools/issues/320)); the draft assistant's
command ([#333](https://github.com/JustinGOrefice/SportsTools/issues/333)); team defences and
individual defenders projected and valued
([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)); and the matchup win chance
checked against past seasons ([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)).
The same evening they went to the server (Phase 4). The web app's Draft page
([#332](https://github.com/JustinGOrefice/SportsTools/issues/332)) and the forecast its board
ranks players by before a season
([#331](https://github.com/JustinGOrefice/SportsTools/issues/331)) came after that. So did the new
later-season values, on 2026-12-27: a player's later seasons count how far he may score
from his expected rate, rookie picks are on the new scale, and a stash has to add 60 points in
place of 17 ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1); "Player values"). All
of that is on the server since the evening of 2026-12-27 (Phase 4). The kickers' two changes are
since the morning of 2026-12-28: the harder pull towards their average
([#349](https://github.com/JustinGOrefice/SportsTools/issues/349)) and the small spread that their
later seasons count (Phase 7, Kickers).

On 2026-12-10 the template was initialized as `sportstools`, and the facts the first draft
could not check were read from the providers' own pages. The owner chose the projection
source and the odds provider, accepted the reading of Sleeper's terms and read the
sportsbooks' Pennsylvania terms. The repository's settings and rulesets were applied, and the
Sleeper connection was merged.

## What the research changed

Three findings from 2026-12-10 shape the plan. The second one changes a stated goal.

1. **Sleeper fits well.** Its API is public, read-only and needs no login: a username leads to
   the leagues, rosters, matchups, scoring settings and trending adds and drops. Two
   consequences follow. The tool can never set a lineup or submit a waiver claim, so it
   recommends and the owner makes the move in Sleeper. And projections are not part of the
   documented API, so they need a separate source.
2. **FanDuel and DraftKings cannot be connected to.** Neither offers a public API for customer
   accounts, and both terms of use prohibit automated access and scraping. A tool that logs in
   for the owner puts both accounts at risk of closure. The replacement has three parts:
   - Odds come from a licensed odds-data provider that carries both books.
   - Promotions are entered by hand, because they are specific to an account and only visible
     when logged in.
   - Bets are logged by hand or imported from a CSV file.
3. **A native store app is the expensive path.** Apple requires licensing and geo-restriction
   for real-money gaming apps (guideline 5.3.4). This tool takes no bets and the guidelines do
   not address information-only betting tools, but developers report reviewers treating betting
   tips and predictions as gambling content. The plan is one responsive web app that installs
   to the home screen (a PWA), with a native wrapper considered only after the tool is useful.

The first draft checked these points through search results and Apple's guideline page.
Phase 0 then read Sleeper's documentation and terms, the odds providers' pages and Google
Play's gambling policy, and "Phase 0 findings" records what they say. The findings confirm
the first and third points and add one change: no free, documented source of projections at
the statistic level exists, so the start/sit engine needs a baseline projection of its own.
The sportsbooks' Pennsylvania terms could not be opened by an automated reader, so the owner
read them and found nothing against the second point. Sources are listed at the end.

## Scope

This is a personal tool for one person: the owner, with their own leagues and their own
sportsbook accounts. Opening it to other people would raise its own legal questions (gambling
advertising rules, redistribution terms for odds data, app store review) and is not planned.

The owner bets in Pennsylvania, where online sports betting is legal for people aged 21 and
over who are physically in the state, and where FanDuel, DraftKings, BetMGM and Fanatics
operate. Only promotions and markets offered in Pennsylvania are considered: the markets are the
ones on `pa-markets.toml`, a list the owner keeps by hand, which may hold a market before it is
confirmed in the book's app, as Phase 5 describes. A price the owner types in to check is judged
in any market, with a warning when it is not on the list ("A price typed in" in Phase 6).

Paid services start on their free tiers: odds data, projections and hosting. Each is upgraded
only when a limit named under "Decisions" is reached.

The tool will not:

- log in to, scrape or place bets on any sportsbook;
- change anything in Sleeper;
- store sportsbook credentials. The secrets are data-provider API keys and the web app's
  password hash and push key, in `.env`; the backup bucket's keys, in `deploy/offsite.env`;
  and the client certificates' CA key and each device's certificate file, kept outside the
  repository. None is a sportsbook's.

## Legal and compliance

Following the law is a requirement for every phase, and this repository is public. The rules
below apply to all work here. They are not legal advice. They rest on regulator and tax-agency
pages and on search results read on 2026-12-10, and
[#11](https://github.com/JustinGOrefice/SportsTools/issues/11) confirms each one against its
primary source before the phase that depends on it.

| Rule | Reason |
|------|--------|
| Every bet is placed by the owner, by hand, in their own account, while in Pennsylvania | Pennsylvania prohibits betting on behalf of another person, and has every book's terms prohibit letting anyone else use an account and betting from outside the state (58 Pa. Code §§ 1401a.7 and 1408a.4, quoted under "Pennsylvania's sports wagering regulations") |
| The tool covers one person's own accounts. It has no features for other people's bets or for a second account at a book | The same regulations |
| No automated access to a sportsbook and no stored sportsbook credentials | The sportsbooks' terms of use, which § 1408a.4 has prohibit betting by automated software |
| Each promotion is used within its own terms, which are entered with it. Hedge suggestions were held back until both books' terms had been read, which the owner did on 2026-12-10. No hedge is worked out for a BetMGM promotion or sent to BetMGM | Hedging appears to be legal in regulated states, but a book's terms may restrict it, as BetMGM's do ("Sportsbook terms") |
| Data comes from documented sources, within their terms and licences, with attribution where asked. Undocumented endpoints are used only if the provider's terms allow it | Sleeper's terms of use, the odds provider's terms, CollegeBasketballData's and CollegeFootballData's terms, and the CC BY 4.0 licences on nflverse's and Bet Better's data. SportsDataverse's files built from ESPN are used under their CC BY 4.0 licence, as nflverse's are, although ESPN's terms forbid the scripted collection behind them: the owner allowed them on 2026-12-21. "Phase 0 findings" records how each was read, and the owner's decisions on the sources for other sports |
| Sleeper is read only through its documented API, for non-commercial use, without a login, under 1,000 calls a minute, with the player list fetched at most once a day and Sleeper credited wherever its trending data is shown | Sleeper's API documentation allows this much. Its Terms of Use prohibit automated access to its apps and website without written consent, and only Sleeper can say whether the documentation is that consent ("Read again on 2026-12-27") |
| No real data is committed: no league or league-mate names, no bet records and no provider responses. Test fixtures are synthetic | The repository is public, league-mates' data is theirs, and providers restrict redistribution |
| No team, league or sportsbook logos, and nothing that implies affiliation | Trademarks |
| No public picks, affiliate links or promotion of sportsbooks | Gambling advertising and affiliate rules, which a personal tool stays outside of |
| The bet log and its history together record every bet in full: a bet removed from the log keeps its whole row in the history, with when and why, and so does a bet's earlier row when it is matched to its game, given its player, corrected or given another result. The tool reports totals and does not calculate tax owed | Winnings are taxable federally and in Pennsylvania, and losses offset winnings only when they can be substantiated, so a bet taken out of the log, or changed in it, is kept rather than lost |

### The yearly re-read

Terms, licences, regulations and tax rules change, so every source the rules above rest on
is read again each year in August, before the NFL season. The owner chose on 2026-12-26 to
track that here, since a yearly box on
[#11](https://github.com/JustinGOrefice/SportsTools/issues/11) cannot stay ticked. Each read
updates its row's date and records what changed. A change that touches a rule above gets an
issue of its own before any code changes. The next re-read is due in August 2027.

| Source | What to check | Last read |
|--------|---------------|-----------|
| Sleeper's General Terms of Use and API documentation | Personal, non-commercial use of the API, attribution, endpoints outside the documentation ("Phase 0 findings") | 2026-12-27, by the owner, with alternatives researched the same day; terms last updated 2026-12-22 ("Read again on 2026-12-27") |
| The Odds API's terms | Personal use on the free plan, caching, redistribution ("Odds providers") | 2026-12-10, and again in Phase 5; terms last updated 2026-08-31 |
| FanDuel's and DraftKings' Pennsylvania terms and house rules | Automated access, account sharing, hedging, arbitrage and misuse of promotions. Both sites refuse an automated reader, so the owner reads them in a browser ("Sportsbook terms") | 2026-12-10, by the owner |
| BetMGM's Pennsylvania terms and house rules | The same, with its policy on AI and on tools that advise a player ("Sportsbook terms") | The terms on 2027-01-01, by Claude and by the owner, dated 2026-10-06. Its house rules are still to be read |
| Fanatics' Pennsylvania terms and house rules | Automated access, hedging and misuse of promotions. Its site refused a plain download, so they were read through a page reader ("Sportsbook terms") | 2027-01-01, by Claude; the terms dated 2025-06-09 and the house rules 2026-08-31 |
| nflverse's data licence and DynastyProcess's id table | CC BY 4.0 attribution for nflverse, the rankings' terms, and the id table's GPL-3.0 ("Projection sources") | 2026-12-10 |
| CollegeBasketballData's and CollegeFootballData's terms | Use through their own API with the owner's own key, nothing fetched committed | 2026-12-21 |
| Bet Better's data and SportsDataverse's data-use terms | CC BY 4.0 attribution, and the files SportsDataverse builds from ESPN | 2026-12-21 |
| 58 Pa. Code §§ 1401a.7 and 1408a.4 | Betting for someone else, account sharing, location and automated software ("Pennsylvania's sports wagering regulations") | 2026-12-23 |
| The Gaming Control Board's records on college player props | Whether college player props are still unapproved in Pennsylvania ("Pennsylvania and college player props") | 2026-12-22, covering changes through 2026-12-19 |
| The IRS (Topic 419, Publication 529) and the Pennsylvania Department of Revenue | The year's limit on deducting gambling losses and whether the bill to restore 100% passed, Pennsylvania's 3.07% rate on winnings, and what a record of wagers must show (Phase 6) | 2026-12-10 |

## How the confidence percentage works

Every start/sit call carries a percentage, so it needs a definition that can be tested.

- Each player gets a projected points distribution under that league's own scoring rules: an
  expected score and a spread around it.
- The confidence in "start A over B" is the probability that A outscores B that week. A call
  near 50% is a coin flip and the tool says so.
- In version 1 the spread comes from how wrong past projections have been, by position and
  projection size, times a setting that the Phase 7 backtest fits for each projection
  source. The setting is 0.99 for the usage model, the default, and 1.06 for the baseline.
  The usage model has a second setting, 1.03, for a player whose catch scores a full point.
- Two players in the same game are linked by a second setting, the correlation between
  their scores. The Phase 7 backtest measures it, and it is 0: their scores are
  independent. A team defence has links of its own to the players in its game, measured
  in Phase 7 (Team defences).
- Both settings were checked under no points, half a point and a full point for each
  reception. One value of the link fits all three, as does the baseline's spread setting.
  The usage model's spread setting fits no points and half a point, but a full point fitted
  a little wider, so it has a setting of its own (Phase 7).
- Phase 7 measures calibration against past seasons: of all the calls labelled 70%, about 70%
  should have been right. The backtest now does this on made-up leagues, for players who went
  on to play. The percentages are still estimates: the owner's own rosters, injuries and late
  scratches are outside what it checks.

## Phases

Sizes are rough, for part-time work: S is a few days, M is one to two weeks, L is several weeks.

| # | Phase | Size | Done when | Issue | Status |
|---|-------|------|-----------|-------|--------|
| 0 | Foundations and decisions | S | Template initialized, projection source and odds provider chosen, unchecked facts confirmed | [#2](https://github.com/JustinGOrefice/SportsTools/issues/2) | Done |
| 1 | Sleeper connection | S | One command lists every league and current lineup for a username | [#3](https://github.com/JustinGOrefice/SportsTools/issues/3) | Done |
| 2 | Start/sit engine | M | A weekly report per league gives the recommended lineup with a confidence for each call | [#4](https://github.com/JustinGOrefice/SportsTools/issues/4) | Done |
| 3 | Waiver wire | S | Each league gets ranked pickups with a drop for each, or "no move this week" | [#5](https://github.com/JustinGOrefice/SportsTools/issues/5) | Done |
| 4 | Web app | L | The same reports are usable from a phone browser and install to the home screen | [#6](https://github.com/JustinGOrefice/SportsTools/issues/6) | In progress |
| 5 | Odds and promotion maximizer | M | Each active promotion gets a recommended play and its expected value in dollars | [#7](https://github.com/JustinGOrefice/SportsTools/issues/7) | Done |
| 6 | Smart bets and tracking | M | A list of bets priced better than fair value, with stakes, and a log that scores past bets | [#8](https://github.com/JustinGOrefice/SportsTools/issues/8) | Done |
| 7 | Model quality | L | Confidence figures are calibrated against past seasons and the results are published in the app | [#9](https://github.com/JustinGOrefice/SportsTools/issues/9) | Done |
| 8 | Extras | — | See "Other features worth building" | [#10](https://github.com/JustinGOrefice/SportsTools/issues/10) | In progress |

Phases 2, 3 and 6 are marked done since their issues closed as complete on 2026-12-12,
Phase 7 since #9 closed on 2026-12-17, and Phase 5 since #7 closed on 2026-12-26, with the
promotion work left in #83 and #188, and in #223 and #190 until they were built on 2026-12-28 and
2026-12-31. What
their sections below still list as left
is tracked in the open issues ("Open issues") or has no issue yet. Phases 4 and 8 stay in
progress while #6 and #10 are open.

Phases 1 to 3 build on each other. Phases 5 and 6 depend only on Phase 0, so they can start
whenever betting is more useful than fantasy work.

### Phase 0: Foundations and decisions

Done on 2026-12-10, with the results under "Phase 0 findings":

- The template was initialized with `scripts/init.sh sportstools`, and every check passes.
- Sleeper's rate limit, its attribution request and its terms were read. This covers the
  Sleeper check in [#11](https://github.com/JustinGOrefice/SportsTools/issues/11) that gates
  Phase 1.
- Projection sources were compared, and their licences were read.
- Odds providers were compared, with each one's coverage, free quota and way of counting use.
- Google Play's gambling policy was read.
- The owner read the FanDuel and DraftKings terms for Pennsylvania.
- The owner settled the projection source, the odds provider and the reading of Sleeper's
  terms, as "Decisions" records.
- The owner installed the Claude GitHub App and stored the review token, and
  `scripts/github-setup.sh` applied the repository settings and the rulesets in
  `.github/rulesets/`. Claude now reviews every pull request, and `main` requires its
  approval and every check.

One point applies to any new environment. A restricted development or CI environment has to
allow the data hosts: `api.sleeper.app`, `api.the-odds-api.com`, the hosts `nflreadpy`
downloads from, and `releases.astral.sh`, which uv downloads Python 3.15 from. Nothing is
blocked on the owner's machine.

### Phase 1: Sleeper connection

- A typed client for users, leagues, rosters, matchups, league settings, the player list and
  trending players, with caching, retries and a rate limiter set well below Sleeper's 1,000
  calls a minute. The player list is about 5 MB and is fetched at most once a day. Only
  endpoints in Sleeper's documentation are called.
- Models for each league's scoring settings and roster slots, since both differ by league.
- Tests run against synthetic responses in Sleeper's format, so no real league data is
  committed. Live calls sit behind the `integration` marker that `pyproject.toml` already
  defines.

Built on 2026-12-10, in `src/sportstools/sleeper/`:

- `sportstools leagues` lists a username's leagues, and `sportstools lineup` shows the
  current lineup and bench in each. The username comes from `SLEEPER_USERNAME` in `.env`.
- The client allows itself 100 calls a minute, a tenth of Sleeper's limit. It retries a
  failed call up to three times and caches every response in the user's cache directory,
  outside the repository.
- The season state, the player list and the trending adds were read from the real API, and
  all 12,229 players parsed. Both commands have since been run against the owner's account,
  and each league's slots, bench, reserve and taxi squad came out as Sleeper gives them.

### Phase 2: Start/sit engine

- Projection sources sit behind one interface so a source can be swapped without touching the
  rest. Projections must be at the statistic level (yards, catches, touchdowns), because points
  have to be recomputed under each league's scoring.
- Phase 0 found no free, documented source of projections at that level. The first source
  is a baseline built here from nflverse results, as "Phase 0 findings" describes.
- A lineup optimizer fills every slot, including flex and superflex, to maximize expected
  points.
- Each decision reports the confidence defined above, plus the main reasons behind it.
- Injury status, bye weeks and players whose games have already started are respected.
- Output is a CLI command and a single HTML report, so it is readable on a phone before the
  web app exists.

Built so far, on 2026-12-10, in `src/sportstools/projections/`:

- `sportstools projections` lists the owner's players in each league with their projected
  points under that league's scoring, the spread around each and the opponent.
- The nflverse adapter reads two seasons of player statistics and schedules through
  `nflreadpy`, which is now a dependency, and keeps them in the user's cache directory. It
  turns each game into a stat line in Sleeper's stat names, so a league's scoring settings
  score it directly. Players are matched to Sleeper ids with DynastyProcess's id table,
  as "Projection sources" describes. For 2025 and 2026 it matched 786 players and missed 17.
- The baseline projects each statistic as the average of a player's games this season and
  last, weighted towards the latest, pulled towards the average for his position, and
  scaled by up to 10% for the points the betting lines expect from his team.
- Every source meets one interface in `projections/base.py`: it projects each player's
  stat line for a week, and `projections/scoring.py` turns that into expected points and a
  spread under a league's scoring. The baseline was the only source until the usage
  model of Phase 7 joined it on 2026-12-11, and the outlook and the spread work with
  either.
- The spread is the typical miss (root mean square) of the source's own past projections,
  by position and projection size. It is measured under each league's scoring, projecting
  each earlier week from only what was known before it.
- The baseline's settings were compared on 25 weeks, from week 4 of 2025 to week 13 of
  2026, with half a point per reception. They matter little: for players projected for 5
  points or more, the typical miss was between 6.8 and 6.9 points whatever the setting. The
  adjustment for expected team points helped only when it was limited to 10%. Since 2026-12-27
  kickers have a harder pull of their own towards their average (Phase 7, Kickers).

What the baseline leaves out:

- Snap counts, injuries and the opposing defence, so it is slow to notice a change in a
  player's role. The usage model of Phase 7 takes in snap counts, the opposing defence and,
  since 2026-12-17, the injury report
  ([#79](https://github.com/JustinGOrefice/SportsTools/issues/79)).
- Team defences and individual defenders, which have models of their own since 2026-12-26
  that both sources use (Phase 7, Team defences and Individual defenders).
- Week 1, beyond what last season says of a player. nflverse has no statistics of a season
  until games are played, and before 2026-12-23 the missing file would have stopped every
  command that reads them. Now a 404 for the newest season's file means there are none yet,
  as long as the schedule shows no game played after week 1: projections rest on last season's
  games, which both sources count at half weight, and a rookie has none. That holds on
  opening night too, once the first score is in and the statistics are not out, as the owner
  chose on 2026-12-23 over an error. A file missing once a game of a later week has been
  played, or for a past season, a failing server and no network are still errors. The schedule
  read may be up to a day old, as any download may. Snap counts and injury reports are asked
  for a season at a time, so a season without them no longer costs last season's.
  - Each report and page that rests on the projections says that nflverse has no statistics
    of the season yet, so that they rest on last season's games and a player without any has
    none. The projector gives the note, the last before the credits, so that every report has
    the same words, and the digest puts it before its leagues. It goes once the season has a
    statistic, though most players then still rest on last season alone.
  - What a player scored in week 1 comes from Sleeper, as in any week, and a week's own
    statistics never count in its projections. So on made-up data week 1's start/sit calls,
    matchups and exposure were the same before the statistics came out and after, with both
    sources. Without them, in a finished week 1 the lineup review would count every player
    with earlier statistics as absent, the draft, trade and waiver reviews would give each
    player 0, and the backtest would grade the week with no players, so they wait until the
    season has any statistics.
    Once it has, a finished week 1 waits for the statistics of each of its games, as any
    later week does since #342. Before, a week was graded once its games were final, even if
    the statistics covered only some of them: the lineup review could count a player whose game
    was not in them as absent, and the draft, trade and waiver reviews gave him 0 points. The
    owner chose the change on 2026-12-24 ("Decisions"): a finished week waits for every final
    game's statistics, looking again every 5 minutes once nflreadpy's copy of a day is past,
    and is graded anyway after 3 days, naming the game left out; and a player Sleeper gave
    points is never said not to have played.
    These are Claude's choices: the 3 days, which count from the game's kickoff; that a game
    is in once both its teams have a statistics row; that a game with no kickoff time is not
    waited for; that a review names the game a week waits for, up to 3 of them and a count
    past that; and that a player in a game without statistics is never said not to have
    played, whatever Sleeper gave him. On nflverse's data of 2013 to 2026, none of the 3,635
    finished regular-season games lacks statistics, so no past week's grade changes.
  - A built dataset is kept for six hours. One whose schedule shows a game played and that
    has no statistics of the season, or, since #342, one with a game a week still waits
    for, is not kept, so each command builds it again and asks for them. Building one took
    about a second on the owner's computer with the downloads kept. The web app holds it in
    memory for five minutes, so that pages opened together do not each build it. While the
    copy of the schedule is from before the game, a dataset is kept for its six hours as
    before. The web app used to count those hours from when it read the dataset, and one
    read from the cache could already be six hours old, so a page could show one from
    before the game for about twelve. It now counts them from when the dataset was built,
    and holds any for five minutes at least.
  - Tests run each weekly command and the web app's pages on made-up data with the
    statistics missing, before the first game and the morning after it, and the alert and
    digest watches before it. nflverse answered 404 for 2027's file on 2026-12-23.
  - nflreadpy 0.2.0 does not ask for a season's player statistics before its own current
    season, which changes in the week after Labor Day, and gives an error of its own in place
    of the 404. Its update failed these tests on 2026-12-31. That error now counts as the 404
    does, under the same rule, and the tests set nflreadpy's season, which it otherwise takes
    from the computer's date. Without this, the weekly pages and the reviews would have failed
    from the day Sleeper moved on to 2027 until 2027-09-08.
  - The betting lines the owner chose for week 1 are shelved
    ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)): on 2026-12-24 the owner
    chose no paid plan of The Odds API, and the free plan cannot give the data they need to
    work, as "Decisions" records.
  - How far week 1's projections miss was measured on 2026-12-24
    ([#247](https://github.com/JustinGOrefice/SportsTools/issues/247)), and its confidence
    figures need no change. Each spread is the typical miss of weeks 4 and later, which week
    1 borrows. `scripts/week_one_spread.py` replays nflverse's 2014 to 2026 seasons with the
    backtest's code, 13 of each week before week 4 and 185 later weeks, for both sources
    under no points, half a point and a full point for each reception, with nflverse's own
    ids standing in for DynastyProcess's table. It starts in 2014 so that every week 1 has
    last season's snap counts behind it, which the usage model reads: nflverse has them from
    2013.

    | Week | Start/sit calls: best-fitting multiple of the spreads shown | Players: miss over spread, against weeks 4 and later |
    |------|------|------|
    | 1 | 0.88 to 0.97, every range reaching 1.00 but the baseline's with a full point for each reception, 0.79 to 0.99; right 0.3 to 1.3 percentage points more often than stated | 0.98 to 1.03, every range holding 1 |
    | 2 | 1.00 to 1.07, every range holding 1 | 0.98 to 1.00, every range holding 1 |
    | 3 | 1.08 to 1.15, every range holding 1 | 1.02 to 1.06; with a full point for each reception 1.05 with the model and 1.06 with the baseline, ranges 1.01 to 1.09 and 1.02 to 1.09 |

    With the usage model and half a point for each reception, week 1's 21,840 calls stated
    60.8% and were right 61.9% of the time (± 1.4), and its 2,751 players projected for 5
    points or more missed, for their spread, 1.018 times as far as the later weeks' (0.97 to
    1.06). Under a full point for each reception, week 1's calls with the baseline would fit
    spreads a little narrower and week 3's players lean the other way, but in each the other
    measure still fits the spreads shown, so no week has a setting of its own. A rookie has no
    projection in week 1, so none is counted. The script is to be run again once 2027's
    regular season is played: a season counts in a week's ratio only with its later weeks.
    That run left out the Rams' players to 2015, the Chargers' to 2016 and the Raiders' to
    2019 ("Teams that have moved", in Phase 7).
  - Whether week 1's projections lean high or low for three groups was measured on
    2026-12-26 ([#318](https://github.com/JustinGOrefice/SportsTools/issues/318)), as the
    owner chose on 2026-12-23 ("Decisions"), and nothing changes. The groups are a player
    on a team other than the one he last played for, and tight ends and running backs who
    stayed; quarterbacks and receivers who stayed are a check and get no multiple, and
    kickers are left out. `scripts/week_one_bias.py` replays week 1 of nflverse's 2014 to
    2026 seasons with the backtest's code, for both sources, with nflverse's own ids
    standing in for DynastyProcess's table and none of the owner's leagues. For each group
    it fits the multiple of the projected points with the least squared miss on 2014 to
    2019, kept to two places, and grades it on 2020 to 2026 against no multiple, each team's
    game in a season one unit for the margin. Under half a point for each reception, with
    the usage model and players projected for 5 points or more:

    | Group | 2014 to 2019: players, miss, points scored over projected | 2020 to 2026 | Multiple | Squared miss on 2020 to 2026 with it, less without |
    |------|------|------|------|------|
    | On a new team | 199, -0.94 ± 0.93, 0.895 | 263, -1.07 ± 0.82, 0.882 | 0.86 | -1.03 ± 2.50 |
    | Tight ends who stayed | 131, -0.00 ± 1.06, 1.000 | 169, -1.38 ± 0.78, 0.819 | 1.00 | 0 |
    | Running backs who stayed | 269, -0.58 ± 0.79, 0.941 | 293, -0.40 ± 0.76, 0.962 | 0.94 | +0.17 ± 1.06 |
    | Quarterbacks and receivers who stayed | 533, -0.02 ± 0.75, 0.998 | 628, +0.02 ± 0.65, 1.002 | none | none |

    - No multiple did better on 2020 to 2026 by more than its margin, so by the owner's rule
      none is used. With the baseline the multiples were 0.89, 1.04 and 0.96: the first
      cut the squared miss by 0.15 ± 2.00, and the other two added to it, the tight ends'
      by 0.88 ± 0.53.
    - With the usage model players on a new team scored about 11% less than projected in
      both halves, each by a little more than its margin; with the baseline 10% and 7%,
      within the margins. A multiple of 0.86 takes the usage model's lean away, but week
      1's misses are so wide that it changes the squared miss by less than chance does.
      Counting every player, not just those projected for 5 points or more, gave the same
      with the usage model: 0.85, -0.52 ± 1.59.
    - Tight ends were projected right on 2014 to 2019 and about 18% too high on 2020 to
      2026, so a fit on the earlier seasons cannot carry to the later ones. Running backs
      leant a little low in both, within the margin.
    - With no points or a full point for each reception, one multiple of the 12 did better:
      the usage model's tight ends with no points, at 0.99, by 0.18 ± 0.13. With a full
      point their multiple, 1.02, did worse by more than the margin, so it is not taken as
      a setting either.
    - The script is to be run again once 2027's week 1 is played.

Built on 2026-12-10, in `src/sportstools/lineup/`:

- `sportstools start-sit` recommends a lineup for each league, lists the changes from the
  current one and prints every call with its confidence and reasons. `--html FILE` writes
  the same report as one HTML page that loads nothing, so it opens from a file on a phone.
- The optimizer treats the lineup as an assignment problem and solves it exactly, so a
  flex or superflex slot never takes a player who is worth more in another slot. Lineups
  worth the same are settled in favour of the one that keeps the most current starters
  starting, and then the one that leaves the most of them in their slots.
- A change is a player coming into the lineup or going out of it. A starter who stays in
  it is never a change, whichever slot he ends up in. When the player coming in only
  fits a slot another starter holds, that starter's move is listed under the change it
  makes room for, in the reports and in the web app.
- The confidence in a call is the probability that the starter outscores the best
  alternative: the player who would come into the lineup if the starter were taken out,
  which is not always a player of the same position. Both scores are treated as normal,
  with the projection's spread as the standard deviation. They are independent, except
  that two players in the same game are linked by `SAME_GAME_LINK`, which is 0. A call
  within 5 percentage points of 50% is labelled a coin flip, and the report says what
  the Phase 7 backtest checks about the figures and what it does not.
- The reasons come from the outlook: the gap to the alternative, how that gap compares
  with the spread, who a new starter replaces and why, an injury status to check before
  kickoff, and a projection that rests on fewer than four games.
- A player whose game has kicked off is locked where he is. A player on a bye, or listed
  as out, doubtful, on injured reserve or suspended, is not started. A questionable
  player stays eligible at his projection cut by 11%, with a warning and the player to
  start if he sits.
- A player with no NFL team is not started either (#470, 2027-01-01), as `alerts` and `matchups`
  already had it: until then a starter with no team was left in, and one on the bench could fill an
  empty slot. One with statistics for this week's game, or with points other than 0 in Sleeper for
  the week (#541, the same day), was let go after it, so he stays locked where he is. `waivers` and
  `trade` go by those points too since 2027-01-02 (#558). The review of a past week does not know
  which team a player had then, so it takes nobody to have had none.
- A starter who has played this week, was let go and then signed by a team whose game is still to
  come counts for the points he has, with nothing added for the second game, and is locked in his
  slot (the owner's decision of 2027-01-02, #561). Points other than 0 in Sleeper before his own
  game kicks off say that he has played. So do statistics for the week with another team, from
  when nflverse has them, except in the alerts, which read none. Once the second game has kicked
  off the points may be from either, so until the statistics are in he counts as any starter in
  it. Before the playoffs `start-sit`, `waivers` and `trade` read the points, one request a
  league, only when somebody who may be in the lineup has no NFL team, or another one than in his
  last game.
- Once every game of the week has kicked off no change is listed, as nobody can come in any more
  (#542, 2027-01-01). Until then a starter with no game is taken out even when nobody on the bench
  fits, since a free agent may still be picked up.
- Out and doubtful cover only the next week to be played (#436, 2027-01-01), as the projections
  and the values already had it. In the lineup of a later week a player listed as either counts
  at his full projection, with a warning to check his status: in the later weeks of `playoffs`,
  the other week of a round in `matchups`, and `start-sit`, `matchups` and `alerts` with a later
  `--week`. Injured reserve, suspended and the like still rule him out of every week. The chances
  run a little high where he misses more than one game.
- A starter without a projection, such as a player with no past games, is left where the
  owner has him. A bench player without one only fills a slot that would otherwise be empty.

What the lineup engine leaves out:

- Players on the reserve and taxi lists. Starting one takes a roster move first.
- The chance that a questionable player sits, which only the reasons give. His projection
  is cut by 11% for the next game, for the smaller score of those who play (Phase 7,
  "Questionable players").
- A second position. The outlook carries one position for each player, so a player
  Sleeper lists at two is only moved into slots for the first. He is never moved out of
  a slot Sleeper already has him in.
- A link between two players in the same game other than 0. Phase 7 measured it and
  found none, so `SAME_GAME_LINK` holds the scores independent.
- Reasons from inside the projection, such as a player's recent usage or his team's
  expected points. The outlook does not carry them yet.

The owner ran `start-sit` against their leagues on 2026-12-11, with the baseline and with
the usage model, in a week whose Thursday game had been played. The sums were checked
there: each lineup's projected total is the sum of its starters, the changes add up to the
gap between the two totals, and each call's alternative is the player who would come in.
Players in the game already played were locked, and players on injured reserve were not
started. No result of that run is recorded here, because it is real league data. It showed
two things:

- A change is listed even when the call behind it is a coin flip. Several of the changes
  were worth a few tenths of a point at about 50%. The waiver targets leave a coin flip
  out, and the lineup's changes do not. The owner decided on 2026-12-11 to keep such a
  change and mark it. Each change now carries the probability that the player coming in
  outscores the one going out, and the list says "a coin flip" when that is within the
  coin-flip range. The recommended lineup is as it was, so the backtest and the review of
  past lineups are untouched. Leaving the change out was the other choice, and it would
  have changed both.
- A call just inside the coin-flip range and one just outside it can both print as 55%,
  one labelled a coin flip and one not, because the label is decided before rounding.
  This is left as it is.

It was run again that day once the changes were marked, and the two that were coin flips
said so, on the command line and in the service's answer.

From 2026-12-21 a team whose lineup decides nothing gets no calls, only the reason, on the
command line, the Lineup tab and the leagues page
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). Until then such a team was
still told of changes to make:

- In a week of the league's playoffs, a team Sleeper lists no game for, while it pairs
  other teams, has a bye or is out. The rule and its words are the lineup alerts', in
  `lineup/alerts.py`, and both read them from there. A later round Sleeper has not paired
  yet pairs nobody, so it still gets calls, and the alerts now check it too.
- After the league's last playoff week, from its settings, its season is over, and the
  calls and the alerts say so with the week its playoffs ended. The waiver targets still
  look at such a week, which is left for later.
- The web app's own "This team has no players." gave way to the engine's words, which the
  service now sends with the reason for any team without calls.
- The weekly digest takes the reason from the calls, so a team without a game keeps its
  line, and a league whose season is over gets a line that says so. The rule for a team
  with no players is the alerts' too: one with only reserve or taxi players has nobody to
  start, so it is told that before anything is said of its game.

It was tested with made-up leagues only. No result is recorded here.

Still to do: look at the page on a phone.

### Phase 3: Waiver wire

- The free-agent pool for a league is every player minus the ones on its rosters.
- Ranking combines next-week and rest-of-season value, the owner's weakest positions, upcoming
  byes and Sleeper's trending adds.
- Each target is paired with the player to drop, and with a suggested bid where the league
  uses a waiver budget.
- "No move this week" is a normal result when nobody available clearly beats the bench.

Built on 2026-12-10, in `src/sportstools/waivers/`:

- `sportstools waivers` lists up to five targets for each league, best first, each with
  the player to drop, a suggested bid and the reasons. `--html FILE`, on this command and
  on `start-sit`, writes one page with each team's lineup and its waiver targets under it.
- The pool is every player Sleeper lists who has an NFL team, plays a position the league
  can start and is on none of the league's rosters, reserve and taxi lists included.
- A target's value is the expected points the move adds to the team's best lineup, summed
  from the current week to the league's last week of playoffs. That week comes from the
  league's settings: its first week of playoffs, how many teams make them (which sets the
  rounds) and whether a round or the final lasts two weeks. Where the settings do not say,
  it is week 17. The lineups are the start/sit engine's. That one figure covers the four
  things the ranking was to combine, apart from trending adds: this week and the rest of
  the season are both in the sum, a free agent at the team's weakest position adds the
  most, and a bye on either side changes what he adds.
- The drop is the player whose loss costs the lineup least once the target is on the
  team, and among players who cost nothing, the one projected for the fewest points. A
  team with an open roster spot drops nobody, and since 2026-12-31 neither does one with a
  player who can move to an open reserve spot (below). A player with no projection, one
  ruled out by injury and one whose game has started are never the drop.
- A target is listed only when the move adds points and the probability that it does is
  outside the coin-flip range of the start/sit calls. That probability treats the gain
  as normal, with the spreads of the players who enter or leave the lineup each week.
  Otherwise the result is "No move this week".
- The bid is a rule of thumb: the pickup's share of the lineup's expected points over
  those weeks, times five, capped at half of the budget left, and at least $1. Since
  2026-12-21 it also counts the other teams' budgets and the league's last week, and each
  target's bid is worked out from the whole budget left (below).
- Sleeper's trending adds are not points, so they are not mixed into the value. They
  settle a tie, they are given as a reason, and the most-added free agents who are not
  targets are listed apart with why: listed as out, no projection, or not rated. Sleeper
  is credited wherever they are shown.
- A team's player listed as out or doubtful this week counts in full in later weeks. A
  player on injured reserve, a free agent or the team's own, counts from the first week he may
  play, at his projection times the chance that he is back by then (Phase 7, "Injured free
  agents"; the team's own since [#365](https://github.com/JustinGOrefice/SportsTools/issues/365),
  below). Any other
  free agent ruled out by injury is not a target this season, because when he returns is
  unknown. In a dynasty league any of them can be a stash for the seasons after this one.

What the waiver engine leaves out:

- Three or more players missing the same week in a league whose flex slots overlap, such
  as a WR/RB flex beside a WR/TE flex. A player's worth as cover (below) counts every
  number of absences at once where a team's open slots are nested, and each absence and
  each pair of them where they are not.
- The day a player on injured reserve will be back. No documented source gives it, so
  only the first week he may play and the chance that he does are counted.
- The best set of three or more moves taken together. The first two are checked as a
  pair (below), and each move after them is the best with the ones above it made. A set of
  three cost far more and changed no list in made-up searches (below).
- Whether a free agent is on waivers or free to add at once. Sleeper's API does not say.
- What a bid needs to win, beyond the most each other team with players and a manager has
  left. Each bid is compared with this season's contested claims in the league (below),
  but not set from them, by the owner's choice of 2026-12-24.
- Which kind of waiver order a league without a budget uses, rolling or by the standings.
  Sleeper's documented API does not say, so the moves give the team's place in the order
  and how often the league's claims met another team's, and leave the call to the owner.
- Whether budget traded between teams is in Sleeper's figure for what each team has used.
  The bid takes that figure as Sleeper gives it.
- The drop that comes once a player who was moved to reserve to make room no longer qualifies,
  and has to come off it (below). Each such move says so.
- The roster spot that a player already on reserve takes once he no longer qualifies. Sleeper
  locks the roster until he comes off it, and a line above the moves says so (below), but a move
  can still say that a roster spot is open.
- A player on the reserve list who is suspended, a holdout, listed NA or PUP, or on injured
  reserve without the week he went on it, in every week. One who is fit, or listed Out or
  Doubtful, counts in full from the next week, as on the bench, since
  [#427](https://github.com/JustinGOrefice/SportsTools/issues/427) (below), and one on injured
  reserve from the week he may return.
- A move to reserve for a player listed for COVID (COV). Sleeper sends a league setting for it,
  which its help pages do not mention.
- Next season in a keeper league, which gets a warning that a drop can cost more than it
  shows. A dynasty league's moves count the next seasons from the player values of
  [#1](https://github.com/JustinGOrefice/SportsTools/issues/1) (2026-12-17).
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82) tracked the rest until it
closed on 2026-12-24. [#270](https://github.com/JustinGOrefice/SportsTools/issues/270) tracks
the first and the third, defensive players with them. Each of the others gives its reason
above.

The owner ran it against their leagues on 2026-12-11. The sums held: a target's points are
the sum of its weeks, and a week in which the starter it replaces was already locked did
not count. One league showed a fault, fixed the same day. It drops a team each week, the
owner's team was out, and Sleeper showed it without players, as the performance review
had found. `start-sit` said that the team had no players, and `waivers` still listed
pickups for it, each with a bid. A team with no players now gets no targets and is told
why, on the command line, on the HTML page and in the web app, and nothing is projected
for it. From 2026-12-25 such a team in a league Sleeper marks with type 3 is told it has been
cut ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290), below). No result of
that run is recorded here.

On 2026-12-21 the bid began to count the other teams' budgets and the end of the season
([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)):

- A bid is held to a dollar over the most budget any other team with players has left,
  since no team can bid more than it has, and the bid's line says so: "No other team with
  players has more than $5 left." A team out of the playoffs counts, since it can still
  claim. A team Sleeper shows without players does not, and the sentence says "with
  players" because such a team can have more left. Later that day a team nobody manages
  was left out too (below). Each team's budget left is the league's budget less Sleeper's
  `waiver_budget_used`, from the rosters call the waiver targets already made, so no new
  call is made.
- In the league's last week of playoffs, or week 17 where the settings do not say, the cap
  of half the budget left is lifted, because the budget is taken to start again each season,
  so what is left after that week is worth nothing. Sleeper does not do that on its own: its
  fantasy football help page
  ([How does FAAB bidding work?](https://support.sleeper.com/en/articles/1876040-how-does-faab-bidding-work)),
  read on 2026-12-24, says that budgets do not reset or roll over between seasons on their
  own, and that the commissioner resets them. The owner said on 2026-12-21 that their dynasty
  league's budget resets each season. The owner was asked about that league alone. Lifting
  the cap in redraft and keeper leagues was in the plan the owner said yes to that day, but
  whether their budgets start again was not asked and has not been checked. A bid over half
  of the budget left says why. From 2026-12-25 a league that cuts a team each week has its
  last week in the week its last two teams play, and its bid says so
  ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290), below).
- Both are said in the bid's own sentence, so the web app shows them with nothing new.

On 2026-12-21 the targets became moves that can all be made together
([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, each was judged
alone against the roster as it was, so in the playoffs, where many bench players cost
nothing over the weeks left, every target tended to drop the same player:

- The first target is still the move that adds most to the roster as it is, so the
  trade analysis, which takes it for a roster spot a trade frees, is unchanged, and asks
  for that one alone.
- Each target after it is the move that adds most with the moves above it made: their
  pickups are on the bench, their drops are gone and their open roster spots are used, and
  its reasons start "Counted with move 1 made first." So no two drop the same player or
  fill the same open spot, a player picked up above is never the drop, and a move that no
  longer clearly adds points once those are made is left out. A drop above can also leave
  room that a later move fills, and the later move's points count it.
- Each bid came from what the bids above it left of the budget, so all of them could be
  placed, and its sentence said "of the $36 you have left after the bid above". Each was
  still held to a dollar over the richest other team, which could bid on any of them. The
  owner changed that the same day, so that each bid is from the whole budget (below).
- The owner chose on 2026-12-21 to list only moves that can all be made together, not
  backup claims that name the same drop as a move above, which Sleeper would run only if
  the first fails.
- Each move after the first looks at every free agent again, so the list costs more to
  find. On a made-up team of 15 players with 300 free agents, over 17 weeks, as from week 1
  in most leagues, five targets took 2.0 seconds where they took 0.43, 3.0 where they took
  0.73 when later seasons count, and 2.0 where they took 0.42 with two open spots. Over 18
  weeks, the longest, as from week 1 in a league whose final lasts two weeks, they took 2.4
  seconds where they took 0.49, 3.2 where they took 0.79 when later seasons count, and 2.3
  where they took 0.43 with two open spots. Over three weeks, as from week 15, they took
  0.09 seconds where they took 0.02, and 0.20 where they took 0.13 when later seasons
  count. A drop whose later value leaves the move short of one already found is no longer
  tried, which changes no result. The owner said on 2026-12-21 that the time it takes is
  fine.

Later on 2026-12-21 the owner chose that each target's bid be worked out from the whole
budget left ([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)): "We should
allow bidding more than the budget because not all bids will hit."

- Each bid follows the first move's rules from the whole budget left, as if no bid above
  it were placed: at most half of it, or all of it in the league's last week, and never
  more than a dollar over the richest other team. So the bids together can come to more
  than the budget. Each move's points are still counted with the moves above it made
  first.
- The bid's sentence is "of the $63 you have left" on every move. "Suggested bid: $0,
  because the bid above uses the rest of your budget." and the words "after the bid above"
  are gone. A budget spent before the week still gets "Suggested bid: $0, because your
  budget is spent." The notes say once, not on each bid, that the bids are each from the
  whole budget and can come to more than it, since not every claim wins. The first note
  said the moves can all be made together, which their bids no longer always allow, so it
  now says the moves fit on your roster together.
- Sleeper's help pages, read on 2026-12-21, say that claims are settled from the player
  with the highest bid down
  ([How do FAAB and waivers work?](https://support.sleeper.com/en/articles/4678615-how-do-faab-and-waivers-work)),
  and list "You did not have enough FAAB" among the reasons a claim is invalid
  ([Why was my waiver claim invalid?](https://support.sleeper.com/en/articles/3978623-why-was-my-waiver-claim-invalid)).
  The first page is in Sleeper's fantasy basketball help, the second in its football help.
  The football help's own page
  ([How does FAAB bidding work?](https://support.sleeper.com/en/articles/1876040-how-does-faab-bidding-work)),
  read on 2026-12-24, says the same of the order: "Waiver claim priority is determined first
  by bid amount." The notes and the Fantasy Football guide say so. The pages do not say
  whether Sleeper takes claims whose bids come to more than the budget, so nothing is said
  about that.
- On 2026-12-22 the owner asked the notes to say what that order means for the list: a
  move lower in it that bids more than one above it is settled first.

The owner also said on 2026-12-21 that a team nobody manages, an orphan, cannot bid, so it
is no longer counted as a rival
([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)):

- A bid is held to a dollar over the most budget left by any other team that someone
  manages and that has players. A team with an owner or a co-owner in Sleeper's rosters
  call is managed: co-owners count, as they already do when the tool finds the owner's own
  team. Sleeper's API documentation, read on 2026-12-21, does not say how it shows a team
  nobody manages, so a roster with no `owner_id` and no `co_owners` is taken as one. Nor
  does it show `co_owners`, which comes in the answer to a call that it documents. The owner
  chose on 2026-12-23 to keep using it.
- The bid's line says "No other team with players and a manager has more than $5 left.",
  and the notes and the Fantasy Football guide say the same.

On 2026-12-24 the moves began to count a player's worth as cover for an injury
([#248](https://github.com/JustinGOrefice/SportsTools/issues/248), part of
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, every player was
expected to play in the weeks after this one, so a player who would only sit added
nothing and dropping one cost nothing, even when he was the only cover at his position:

- In each week after this one, each quarterback, running back, receiver and tight end in
  the best lineup has a chance of missing his game, by how many weeks ahead it is: 5.5% a
  week ahead, 8.7% two weeks ahead and up to 26.5% fourteen weeks ahead, which stands for
  any week further ahead. This week has none, since its injury report says who is ruled
  out. When a starter misses, the best lineup without him takes his place, so what a
  roster is expected to lose in a week is the sum over its starters of each one's chance
  times what the lineup loses without him. A move's points count what it changes in that,
  in `waivers/cover.py` and `waivers/targets.py`. So a drop who would fill in costs his
  worth as cover, a pickup who would only sit can be worth adding, and a pickup who starts
  counts his own chance of missing. The drop chosen, the ranking, the bid and the stash
  rule use the points with cover in them, and the reasons say what cover adds or costs.
  The variance behind each move's percentage counts whether a starter misses and how
  uncertain the player filling in is.
  For a pickup who would only sit, whose move changes nothing in a week everyone plays,
  the percentage is instead the chance that some starter he would fill in for misses a
  game and he then outscores whoever fills in now, each absence taken alone, and the
  reasons say so. Such a move is listed when it adds points, though that chance is low.
- The chances were measured with `scripts/cover_chance.py` on nflverse's weekly
  statistics, snap counts and injury reports for 2013 to 2025. A starter at a week is a
  quarterback, running back, receiver or tight end ranked among the starters of a league
  of 12 teams by half-PPR points a game, with three games at least, who played in that
  week and was not listed out or doubtful before it. He missed a later game when he had no
  offensive snap in it, whatever the reason. Fitted on 2013 to 2020, the chances expected
  5,173 of the 39,311 later games in 2021 to 2025 to be missed, and 5,001 were. By
  position they were within about 11%: quarterbacks and receivers missed fewer than
  expected, running backs and tight ends a few more. A factor for each position, fitted
  on the first seasons, did no better on the later ones, so one chance serves every
  position. The chances kept are those of 2013 to 2025 together. The seasons from 2023 on
  missed about 15% fewer games than the chances expect. This said 2012 at first, but
  nflverse's file of snap counts for 2012 has no rows, so the script skipped that season
  and the figures are those of 2013 on: run from 2013, it prints the same ones. The Rams,
  Chargers and Raiders count under today's names in the seasons before they moved ("Teams
  that have moved", in Phase 7).
- The trade analyzer's own moves did not count cover at first, but the waiver move it
  takes for a roster spot a trade frees did. They count it since
  [#262](https://github.com/JustinGOrefice/SportsTools/issues/262), below.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-24 the trade analyzer began to count a player's worth as cover for an injury
([#262](https://github.com/JustinGOrefice/SportsTools/issues/262), split from
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, its own lineups
counted every player as playing in every week, so a trade that sent away a team's only
backup at a position looked better than it was:

- Each team's points in a week after this one are its best lineup's points less what it is
  expected to lose when a starter misses the game, with the chances and the counting of
  `waivers` (`waivers/cover.py`; `lineups_without` and `week_cover` in
  `waivers/targets.py`, which the waiver targets use too). A trade's gain
  counts what it changes in that, for both teams, and the variance behind its percentage
  counts whether a starter misses and how uncertain the player filling in is.
- A team over its roster limit drops the player whose loss costs least with his worth as
  cover counted, so its only backup at a position is kept over a player no slot takes.
- The reasons gain a line for each team, `Cover for injuries`, that says what the trade
  changes in what its lineups are expected to lose to starters who miss a game, at the
  chances of the weeks shown, when it rounds to a tenth of a point or more. A trade that
  sends away a starter can lower that too, since the weaker starter in his place costs less
  to lose, so the line speaks of the lineups and not only of the bench.
- The percentage stays the normal approximation from the gain and its variance, so it is
  above 50% exactly when the gain is above zero. The waiver targets give a pickup who would
  only sit another chance, that some starter he would fill in for misses and he then
  outscores whoever fills in now. A trade has no such case: one that changes no lineup in a
  week everyone plays is judged from its gain and variance like any other.
- This week counts no cover, since its injury report says who is ruled out. When a player in
  the trade has played this week and the trade counts from next week, next week counts as a
  week ahead.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-24 the cover counted two players missing the same week too
([#259](https://github.com/JustinGOrefice/SportsTools/issues/259), split from
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, each absence was
counted alone, so a bench player who would fill in for two starters at once was worth a
little more than shown:

- Each player misses on his own at the chance above, so two miss the same week at the
  chance squared. What a roster is expected to lose in a week is now the chance times what
  each starter costs alone, plus the chance squared times what each pair costs together
  beyond that, in `waivers/targets.py`. A pair can be two starters or a starter and the
  bench player who would fill in for him, so a pickup who would fill in but misses the
  game too is worth a little less. `best_starters_absent` in `lineup/advice.py` works out
  the lineup without a pair only when their absences meet: the lineups without each share
  a slot whose starter changes or a player who comes in, or one comes in for the other.
  Two that do not meet cost together what they cost apart. Three or more that meet are
  left out.
- The search for each move stays exact. A free agent's bound adds, for each pair, the
  chance squared times the lesser of what the pair costs together and his points over his
  gain, and the lineups without pairs are worked out only for a free agent whose move
  could still beat the best found with each absence alone counted. On a made-up team of
  15 with 300 free agents and 16 weeks counted, a run takes about 5.5 seconds, beside 4.7
  before; 50 made-up searches with the bound and without it found the same moves.
- `scripts/cover_chance.py` checks that two absences are unrelated. Of the pairs of
  starters looked at in the same later week from 2021 to 2025, the chances fitted on 2013
  to 2020, squared, expected 30,499 to have both missed it, and 27,873 did: 8.6% fewer, a
  little more than the 6.5% fewer that the 3.3% fewer single absences give squared.
- For a pickup who would only sit, the percentage still takes each absence alone.
- The trade analyzer (#262) counts the pairs too, through `lineups_without`, `week_cover`
  and `expected_loss` in `waivers/targets.py`.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-24 the first two moves began to be checked as a pair
([#261](https://github.com/JustinGOrefice/SportsTools/issues/261), split from
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, each move was the
best with the ones above it made, so two moves that are not the best alone could add more
together than the list's first two:

- Each of the two moves that add most to the roster as it is, each picking up someone
  else (`LEADING_FIRSTS` and `_Roster.leading` in `waivers/targets.py`), is counted with
  the best move after it. When another pair adds more than the best move and the best
  after it, by a margin outside the coin-flip range given the spread of all four moves
  counted as if apart, the pair that adds most is listed first, and its first move's
  reasons start "Listed first with move 2: together they add ... points more than adding
  ... and the best move after it." The moves after the second are chosen one at a time,
  as before. Each bid still comes from the whole budget.
- A pair wins, for example, when the best move alone takes the slot a later pickup
  would fill better, so the second-best move and that pickup add more together.
- On a made-up team of 15 with 300 free agents and 16 weeks counted, a run takes about
  17% longer in processor time: one more roster with a move made, and one more search.
  Looking at three leading moves took 34% longer. On 120 made-up searches with 2 to 8
  weeks counted, no pair beat the moves found one at a time, with two leading moves or
  three, so the check rarely changes a list; it is there for the roster it does. The
  owner chose on 2026-12-24 to look at two.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-24 the cover began to count kickers
([#260](https://github.com/JustinGOrefice/SportsTools/issues/260), split from
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). Before, no chance was
counted for a kicker, so a backup kicker was worth nothing as cover:

- `scripts/cover_chance.py` measures kickers as it does the other positions: the 12
  kickers ranked first by Sleeper's default kicking points a game, with three games at
  least, who played in a week and were not listed out or doubtful before it. A kicker
  missed a later game when he had no special-teams snap in it, whatever the reason,
  including being released. nflverse has no snap counts for 2012, so the measure runs
  from 2013 to 2025, as for the other positions.
- Over those seasons kickers missed 673 of 13,740 later games, about 38% as often as the
  other positions would have: 1.4% a week ahead, rising to 12.3% fourteen weeks ahead
  (`KICKER_MISS_CHANCES` in `waivers/cover.py`). The Rams', Chargers' and Raiders' kickers
  count under today's names in the seasons before they moved ("Teams that have moved", in
  Phase 7).
- The sample does not settle one chance. The share moves a great deal by season, from
  0.3% of the later games in 2014 to 14% in 2024, far more than chance alone would give
  over about 1,000 games a season. Fitted on 2013 to 2020, it expected 159 of the later
  games in 2021 to 2025 to be missed, and 408 were; fitted on the odd seasons, it
  expected 334 in the even ones, and 278 were. The owner chose on 2026-12-24 to count
  kickers at the chance over every season together, which likely counts recent seasons a
  little low.
- A team's defense always plays, so it has no chance of missing a game, and a second
  defense is worth nothing as cover. Defensive players were not measured.
- Kickers count in the trade analyzer too, through the same code, and the waiver and
  trade notes give their chance beside the other positions'. A kicker pickup's cover line
  gives the kickers' chances.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-25 the cover began to count any number of players missing the same week
([#270](https://github.com/JustinGOrefice/SportsTools/issues/270), what
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82) left). Before, it counted
each absence alone and each pair of them (#259), and three or more at once were left out:

- A three-player term would not have been enough. On six made-up rosters of 16 players,
  with the chance of a game 14 weeks ahead (26.5%), the pair count was off from the exact
  expected loss by 0.1 to 1.5 points a week, and adding a three-player term left it further
  off on three of them: at that chance the terms swing from one number of absences to the
  next. A week or two ahead, both were within 0.08 points.
- So where a team's open slots are nested, the expected loss is worked out exactly, over
  every number of absences at once (`_shortfall` in `lineup/advice.py`, through
  `best_starters_absent`'s `chance`). Slots are nested when any two kinds of them take
  positions that do not overlap, or one takes every position the other does: a back slot,
  a flex and a superflex. Then taking the players best first, each into the open slot that
  takes the fewest positions among those that take his, gives the best lineup, so the
  expected points follow from going through the players best first, keeping the chance of
  each count of filled slots of each kind. No lineup is worked out for any set of
  absences, and no pairs are. On 12 made-up rosters with FLEX, SUPER_FLEX and K slots, and
  in the tests with a DEF slot too, it matched the sum over every set of absences, each
  lineup from `best_starters`, to a millionth of a point.
- A league whose flex slots overlap, such as a WR/RB flex beside a WR/TE flex, and a team
  with a starter in a slot his position does not take, keep the pair count.
- The search for each move stays exact. A pickup with nobody dropped saves, in a week, at
  most his points over his gain, only when a starter he can reach misses and he plays,
  and at most what the lineup is expected to lose. On 30 made-up searches, the moves with
  that bound and with every free agent worked out in full were the same.
- The variance and, for a pickup who would only sit, the percentage still take each
  absence alone. What the cover saves beyond that gets the variance of a saving that comes
  only now and then: at most its mean times the points of the players the move adds and
  drops, less its mean squared. So a pickup who would play only when three starters miss
  is not taken for a sure gain.
- The trade analyzer counts it too, through `lineups_without`, `week_cover` and
  `expected_loss` in `waivers/targets.py`; `lineups_without` now takes how many weeks
  ahead the week is.
- On a made-up team of 15 with 300 free agents and 16 weeks counted, a run takes about as
  long as before: 12.3 seconds of processor time, beside 11.9. On 120 made-up searches with
  2 to 8 weeks counted, 77 lists changed, nearly all in which player is dropped: 12 listed
  the pickups in another order, 4 another pickup, and 1 another first pickup. A move that
  stayed changed by 0.06 points over its weeks at the median and 0.84 at the most.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-25 a set of the first three moves was tried and left out
([#270](https://github.com/JustinGOrefice/SportsTools/issues/270)). The first two are
still checked as a pair (#261, above), and each move after them is the best with the ones
above it made:

- In each of the first places but the last, each of the two moves that add most with the
  ones above it made (`LEADING_FIRSTS`) is looked at, and in the last place the move that
  adds most, so a set of three counts four sets (`LEADING_SET` and `_Roster._leading_set`
  in `waivers/targets.py`; with two, it is the pair check). When another set adds more
  than the moves found one at a time, by a margin outside the coin-flip range given the
  spread of every move in both, the set that adds most is listed, and its first move that
  differs says so: "Listed as move 2 with move 3: together they add ... points more than
  adding ... and the best move after it."
- On a made-up team of 15 with 300 free agents and 16 weeks counted, a run takes about 68%
  longer in processor time than with the pair: 21.4 seconds beside 12.7, the median of 7
  teams. On 120 made-up searches with 2 to 8 weeks counted, the lists with a set of three
  were the same as with the pair. The owner chose on 2026-12-25 to keep the pair:
  `LEADING_SET` is 2.
- It was tested with made-up teams only. No result is recorded here.

On 2026-12-24 the moves began to say how each bid compares with the league's claims this
season, and where the team stands in the waiver order in a league without a budget
([#249](https://github.com/JustinGOrefice/SportsTools/issues/249), part of
[#82](https://github.com/JustinGOrefice/SportsTools/issues/82)):

- `waivers` reads the league's transactions from week 1 to the week looked at, with the
  call the review of the waiver moves makes, which the client caches. The claims that went
  through are matched with the failed ones for the same player in the same run as that
  review matches them (#242), in `waivers/history.py`. A claim is contested when Sleeper
  lists another team's claim for the same player in that run.
- In a league with a budget, each bid's line gives how many of this season's contested
  claims its amount is over the winning bid of, and the dearest. They are the claims at the
  player's position once it has 5, or else at every position, and with fewer than 5 in all
  the line leaves them out. A bid equal to a winning bid does not count as beating it,
  since Sleeper's transactions do not say how a tie was settled.
- The owner chose on 2026-12-24 that the comparison only be shown, and the bid stays a rule
  of thumb from the gain: "Show only". The other choice was to pull the bid down when it is
  far over every past claim and up when it would have lost most of them. It was set aside
  because the players worth a big bid, like a starter's backup the day after an injury,
  draw more than a position's past claims, so a cap from them could lose the claim that
  matters most. It can come later if the comparison shows the bids are often off.
- In a league without a budget, each move gives the team's place in the waiver order, from
  `waiver_position` in Sleeper's rosters call, and how many of this season's claims at the
  player's position, or at every position, had another team claiming the same player.
  Sleeper's help page on waivers, read on 2026-12-24, says that with rolling waivers a
  claim can lower a team's rank for later claims, and does not say how the order changes
  or when it resets. Its API documentation does not say which kind of order a league
  uses, so the moves do not say whether a claim is worth the priority.
- It was tested with made-up leagues only. No result is recorded here.

On 2026-12-31 the team's own players on injured reserve, and a trade partner's, began to count
from the week each may return, in `waivers` and in the trade verdict
([#365](https://github.com/JustinGOrefice/SportsTools/issues/365)), as free agents and `values`
counted them already. Before, they counted as out for the season, and nobody on the reserve list
counted at all:

- A player whom nflverse's weekly rosters show going on injured reserve this season, and whom
  Sleeper still lists as IR, counts each week from the first he may play at his projection times
  the chance that he is back by then (`waivers/returns.py`), on the bench or in a starting slot.
- One on the reserve list joins the bench in each week he may be back in, and takes a roster spot
  then, as does one a move sends to reserve. Once more of them may be back than the roster has open
  spots, the player whose loss costs the lineups least goes, as a drop is chosen, the one just
  back among those who can, and counts each week his points times the chance that he is still on
  the roster (`back_on_roster` and `least_worth` in `waivers/targets.py`, `kept` in
  `waivers/returns.py`). The returns are taken to be independent of each other, and every way
  they can fall is counted. Claude's choice.
- A move that fills the last spot such a player would need says so, a week it costs the lineup says
  why, and a move to reserve of such a player says that the spot his return takes is counted. A
  pickup who has played this week takes no spot in it. The trade notes say that the lineups count
  him on either team.
- Anyone else on the reserve list still counts in no week, and so did one who is fit or listed
  Out or Doubtful until [#427](https://github.com/JustinGOrefice/SportsTools/issues/427) (below).

On made-up teams of seven starters and six bench players, with the chances measured for
`returns.py` (19% back in the first game he may play, 53% by the sixth), and 25 made-up free
agents each, 300 teams were run through the version before and this one:

| Teams | How many | Lists that changed | Change in the first move's bid, same first move |
|-------|---------:|-------------------:|------------------------------------------------:|
| Nobody of theirs on injured reserve | 51 | none | none |
| Theirs on injured reserve on the bench only | 25 | 23 | -$0.05 on average, at most -$1 |
| Theirs on injured reserve on the reserve list | 224 | 176 | -$0.16 on average, at most -$3 |

Most lists changed only in their figures, by tenths of a point, and a first move that changed
swapped places with one that added about the same. The changes are small because the measured
chances are low: 19% in the first game he may play. On one made-up star of 20 points a week listed
IR, and a free agent of 12 who would start for him, the free agent's +28.8 points and $50 bid
became +18.2 and $50, the bid still at its most, with the measured chances from the week looked at,
and +1.3 and $16 with made-up chances of 60% to 80%, on the bench or the reserve list. The version
before gave +28.8 and $50 in each case. Of 300 made-up trades, 289 with somebody on injured reserve
on either team, 9 verdicts for the owner's team changed, each to or from too close to call, and 9
for the other team.

For the owner's question, 200 more made-up teams were run with a player still on the reserve list
who is fit, listed Out or listed Doubtful, counted from the next week in full, as he would be on
the bench, against this version, which counts him nowhere. The first move's bid fell by $4.7 on
average for one who is fit (at most $26, 63 teams), $2.8 for one listed Out (at most $17, 65 teams)
and $3.9 for one listed Doubtful (at most $27, 72 teams), and the lists held about 9% fewer moves.
Sleeper locks a roster with a fit player on reserve until he comes off it (above), and a spot held
by an Out or Doubtful tag was gone by the team's next game for 50% and 66% of them.

The owner chose on 2027-01-01 that such players count
([#427](https://github.com/JustinGOrefice/SportsTools/issues/427)). `off_reserve` in
`waivers/returns.py` gives a player on the reserve list who is fit (no status that rules him out,
Questionable among them), or listed Out or Doubtful, a return in full from the week after the one
looked at, and so it does for a player listed Out or Doubtful on the bench or in a starting slot,
whom a move may send there. `waivers` and both sides of `trade` take these beside the returns from
injured reserve, so each joins the bench from the next week and takes a roster spot then, as above.
A move to reserve by an Out or Doubtful tag says that the spot he takes then is counted, and where
the roster lock names only such players, its line says that the moves count that spot in place of
saying they do not. A player who is suspended, a holdout, listed NA or PUP, or listed IR without
the week he went on injured reserve, still counts in no week there. The figures above are from
players on the reserve list alone.

On 2026-12-31 a pickup began to use an open reserve spot before it names a drop
([#367](https://github.com/JustinGOrefice/SportsTools/issues/367)). Before, only the starters
and the bench were counted, so with a player on injured reserve on the bench and a reserve spot
free, the roster read as full. The move named a healthy player to drop, and what he cost came
off its points:

- Each pickup takes the first room there is: an open roster spot, then the spot of a player who
  can move to an open reserve spot, then a drop's (`reserve_spots` in `waivers/pool.py`). The
  stashes between seasons follow the same order. The free reserve spots are the league's
  `reserve_slots` less the players on the reserve list, and a league without that setting has
  none.
- The player who moves is named with the move, on the command line, the HTML page and the web
  app, and its reasons say that nobody has to be dropped. He stays on the team, so his later
  value is not taken off the move and he is not the drop for a move below it. Moving him costs
  the lineup nothing, as he counts as out already.
- He can be moved in any league when Sleeper lists him as IR or PUP (`RESERVE_STATUSES`), and with
  five other statuses where the league's settings let him (below). Sleeper's help pages, read on
  2026-12-31, say that a player listed PUP is "automatically eligible for IR"
  ([Injury Statuses and IR Eligibility](https://support.sleeper.com/en/articles/3570017-injury-statuses-and-ir-eligibility)),
  and the league settings they show for the reserve spots
  ([How does Injured Reserve (IR) work?](https://support.sleeper.com/en/articles/1983643-how-does-injured-reserve-ir-work))
  are for players listed Out, Doubtful, suspended, NA and DNR. That IR needs no setting is read
  from there being none: no football page says it outright.
- The spot is only borrowed. Once he is fit he has to come off reserve, since Sleeper lets a team
  with an ineligible player there add and claim nobody, and then somebody else has to go. For a
  player on injured reserve whose return is counted, that is counted since
  [#365](https://github.com/JustinGOrefice/SportsTools/issues/365) (below), and the move says so.
  For anyone else nothing is counted for that drop, and the move says that too.
- A team over its roster limit has room only once enough of these players have moved to bring it
  under, so its first pickup names each one that takes. With too few of them for that, each
  pickup names a drop as before, and does not say that the team is over its limit. Sleeper's help
  page says that such a team cannot add free agents
  ([Can a team go over the roster limit?](https://support.sleeper.com/en/articles/3956140-can-a-team-go-over-the-roster-limit)).
- Claude's choices: with more of these players than free reserve spots, those with no later value
  go first, then the ones worth most after this season, and then the first by name, because
  between seasons one who is left can be the drop unless he has no later value; and a starter
  whose game this week has kicked off is not moved, since he is locked in his slot and Sleeper's
  help pages do not say whether he can be.
- On 300 made-up teams with no free reserve spot, or with nobody to move, the text, the HTML page
  and the figures were those of the version before. On 200 more with somebody on injured reserve,
  148 lists used a reserve spot, and each had the same pickups, drops, points and bids as the list
  for the same team with him on reserve already. No result from a real league is recorded here.
- A list that uses a reserve spot can add fewer points in all than the version before's: 17 of
  424 did on 600 more made-up teams during the season, by 0.1 to 10.6 points. With a better bench
  player kept, a later pickup adds less, and is left out once it is too close to a coin flip. An
  open roster spot does the same.

The same day the owner was asked whether players listed Out or Doubtful should count too, and
chose that they do, like those on injured reserve and with no drop named, over Claude's
recommendation, which was to mention the spot and still name and count the drop. They then said yes
to suspended, holdout and NA players as well, as Claude proposed. What the owner was shown is from
nflverse's injury reports for 2021 to 2025, over players at 4 or more PPR points a game, with at
least 4 of the team's games left:

| Listed | How many | Spot gone by his team's next game | Not gone that season |
|--------|---------:|----------------------------------:|---------------------:|
| Out | 653 | 50% | 9% |
| Doubtful | 115 | 66% | 8% |
| On injured reserve | 289 stays | none | 53% |

So many of these pickups look better than they are, since the drop still comes. How long the spot
of a suspended player, a holdout or a player listed NA lasts was not measured. How it works:

- Each of the five statuses counts only where the league's own setting for it is 1:
  `reserve_allow_out`, `reserve_allow_doubtful`, `reserve_allow_sus`, `reserve_allow_dnr` and
  `reserve_allow_na` (`reserve_statuses` in `waivers/pool.py`). Sleeper sends them and does not
  document them, and its help pages show a switch for each. Nobody moves by one that is missing.
- Statuses are compared without case. Sleeper's player list of late December 2026 had players
  listed Out, NA and, among those with no team, Sus, and its answer on one draft's picks had a
  player listed DNR. No answer kept has one listed Doubtful, so that spelling is taken from the
  help pages and is not confirmed.
- An Out or Doubtful tag is for one week. The help page
  ([Injury Statuses and IR Eligibility](https://support.sleeper.com/en/articles/3570017-injury-statuses-and-ir-eligibility))
  says that an Out tag reverts "early Wednesday morning" once its week is over, unless he has been
  ruled out for his next game, and that a player whose team has a bye next keeps it, as he does a
  suspended, questionable or doubtful tag. It does not say when a doubtful tag goes, and says that
  a player listed Out can go back to it. The tool took both to cover one week already.
- So the tag counts only when it covers the week the pickup is for, the first whose games are not
  all over (`waivers/tags.py`). A player list has a week's own tags once it is fetched from 9 AM
  Eastern on, on the last Wednesday up to that week's first game. Before that they are last week's,
  and count only for a player whose team has a bye. This goes by the schedule and by when the list
  was fetched, not by when Sleeper's week moves on, which has not been measured. Claude's choice.
- Until the week's last game is over, its tags count only for a pickup whose own game has not
  kicked off. One who has played is on waivers until the league's clear day, in the help page's
  example 12:05 AM Pacific on Wednesday
  ([Waivers for Regular Season & Playoffs](https://support.sleeper.com/en/articles/3978868-waivers-for-regular-season-playoffs)),
  so for him the tag has to cover the week after, as through a bye. Otherwise his move names a
  drop, and the spot goes to a move below for one yet to play. Claude's choice. On Monday evening,
  for 116 made-up teams with a player listed Out or Doubtful, 47 of 101 moves by his tag were for
  a pickup whose next game came after the tag, and 19 of 99 are now.
- Those 19 are pickups whose own team has a bye that week. Each is taken to be free to add at once,
  while the tag still counts, so no drop is named, though he first plays once the tag should be
  gone. Claude's choice: the owner has not decided it.
- Both rules take the league to hold those who have played until a clear day and to have no waivers
  on the other days. The help page
  ([After Game Waivers & Custom Daily Waivers](https://support.sleeper.com/en/articles/3242468-after-game-waivers-custom-daily-waivers))
  says that a league can turn the first off and the second on. Sleeper sends settings that look to
  be these (`waiver_day_of_week` and `daily_waivers`) and does not document them, and neither is
  read.
- A claim that waits for Wednesday can find the tag gone all the same. Claims can run early that
  day too, and whether the tags go before them is not known. A move by an Out tag that covers this
  week alone says that the spot is often gone early on that Wednesday, and the wiki says to look
  again before a claim runs.
- While a player on the reserve list no longer qualifies by the player list, no move uses a reserve
  spot, and a line names him and says that Sleeper locks the roster (`unqualified` in
  `waivers/pool.py`), above the moves or beside "No move this week". A status with a setting of its
  own qualifies unless Sleeper sends the setting as off, and so does COVID (COV), by
  `reserve_allow_cov`. The lock is from the help page on the reserve spots, and no locked roster has
  been seen.
- The line says that the roster will lock when an Out or Doubtful tag that lets him stay should be
  gone before a pickup listed can be claimed: last week's tag, or this week's once one of those
  pickups has played. It counts a player whom a listed move sends to reserve too, since the claim
  for another move can come after his tag has gone. It names the Wednesday for a player listed Out
  alone.
- When the tag of a suspended player, a holdout or a player listed NA goes is not known, so none of
  those is held to a week.
- The stashes between seasons use no spot of a player listed Out or Doubtful, since his tag covers
  none of the seasons they count. The help page on the reserve spots says too that "some players may
  lose temporary injury designations after the season ends".
- The move's reasons say that once he no longer qualifies, often within a week or two where he is
  listed Out or Doubtful, or on that Wednesday as above, he has to come off reserve and somebody
  else has to go, or Sleeper locks the roster, and that this is not counted. The tool's lineups
  have a player listed Out or Doubtful playing again from the next week on while he is on the bench
  or in a starting slot, and one with any other of these statuses out for the season. Nobody on the
  reserve list is in them, so a player listed Out or Doubtful who has moved there is in none.
- With more of these players than free reserve spots, those whose spot should last longest go first
  during the season: IR and PUP, then suspended, DNR and NA, then Out, then Doubtful, with those
  whose Out or Doubtful tag lasts through a bye ahead of those whose tag does not, and within each
  as above. Between seasons the order is as above for them all. Claude's choice.
- A bench player whose game this week has kicked off is not moved where the league's `bench_lock` is
  1, whatever his status. Sleeper sends that setting and does not document it, it is 0 in each of
  the owner's leagues from 2021 to 2026, and the help pages do not say whether such a player can be
  moved. A search result's extract of a fantasy site's page, which could not be opened, says that
  the setting "Locked Bench Players" keeps a bench player from being dropped once his game has
  started, and that he can be dropped after it when the setting is off. So where it is off or
  missing he can be moved, as before. Claude's choice.
- On 1,100 made-up teams, 300 of them between seasons, with the five settings off or missing or
  with nobody on the team so listed, the text was that of the version before. It was on 600 more
  when the rules on a pickup who has played and on a locked roster came in, none of them with a
  player on reserve who no longer qualifies. No result from a real league is recorded here.

On 2026-12-31 `waivers`, `values` and `trade` began to count only the weeks that may still bring
a team first, second or third place
([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)). Before, they read neither
the matchups nor the bracket, so `waivers` told a team on a bye, or already out, to bid and to
drop players for weeks that decide nothing. The rule, and how `waivers` goes by it:

- The rule is the owner's, for every league with playoffs: those three places are paid, and
  "otherwise they dont matter". A week of the playoffs counts in full while the team may, as far as
  is known, play in it a match on the way to the title or the game for third place, the match whose
  place (`p`) is 3 in Sleeper's bracket. That is so however unlikely the team is to get there:
  weighing each week by the chance that it is still playing then, as in a guillotine league, was
  the choice set aside.
- So a bye, a game for fifth place, one in the bracket of the teams that missed the playoffs and a
  week with no game count nothing. A team that lost in the round before the final still counts the
  weeks of the game for third place, where the bracket has one.
- The regular season's games stop counting too once a team can no longer make the playoffs, as the
  owner chose: only once it is out on wins, never because it looks unlikely. As many other teams as
  there are places then have more wins already than it can reach with every result left, those
  against the median included, a tie as half a win. That goes by the week it is, so it holds for a
  later week that is picked too. It is not worked out in a league with divisions, in one whose
  bracket does not follow its standings, or where the standings do not match the weeks played.
- A team with no week left that counts is told why, and outside a dynasty league gets no move. In a
  dynasty league the pickups for later seasons stay, as the owner had said before. They are listed
  as between seasons, `find_stashes`, from the later values `values` shows. That they have no bid,
  that a player whose game has started is not the drop for one and that the reserve spot of a
  player listed Out or Doubtful makes no room for one are Claude's choices. Where the one player
  cheap enough to drop has started his game, and there is no move for that reason, the report says
  so.
- `_team_weeks` in `weekly.py` finds the weeks for any team of a league. It reads this week's
  matchups and the winners' bracket, the matchups of a round that is over where the bracket does
  not say who won it yet, and those of the first round so far for a team in none of its matches
  that may have a bye. Before the playoffs it reads the bracket alone, only once the wins say that
  the team is out. No projection is run for it.
- A round whose weeks are all over goes to the team with more of Sleeper's points, whether or not
  Sleeper has moved on or filled its bracket in. The commissioner's correction (`custom_points`)
  counts in their place where there is one, as it does in the reviews. A tie, or points that are
  missing, keep both teams in, and so does any round not over yet, however far behind a team is.
  Claude's choice.
- Where it cannot be told every week counts, but this one when Sleeper lists no game for the team
  in it: with no bracket, one that names no team yet, results still missing from the standings, or
  a first round with a side nobody is in yet, for a team in none of its matches. A team that may
  have a bye Sleeper has yet to name counts every round after the first.
- In a league that re-seeds, a team still in is followed by the seeds where they can be read. Where
  they cannot, as with divisions, and in any bracket whose later rounds name neither their teams
  nor where those come from, a team still in counts every round from the first that names it, so
  both weeks of a bye over two are left out. Only a team that lost a match on the way to the title,
  or that is in none and cannot have a bye, is out. One that Sleeper gave a game in the first
  round's weeks cannot have one, whichever later week is picked. This does not rest on the chance
  at the title, by which `playoffs` called such a team out while it was still in, until
  [#390](https://github.com/JustinGOrefice/SportsTools/issues/390) was fixed.
- A bracket of a league that re-seeds may name no team on a bye before its first round is over. It
  still shows who makes the playoffs when the teams it leaves out are the best of the standings.
- The start/sit calls, the alerts, the matchups, the digest and the playoffs page are as they were.
  So are the draft board and the reviews' worth today, which count every week up to the league's
  last: that these two do is Claude's choice.
- On your team's bye in the league's playoffs a move could still use the reserve spot of a player
  listed Out or Doubtful (#367), though his tag covers none of the weeks the pickup counts in. The
  owner chose that day to have that fixed
  ([#410](https://github.com/JustinGOrefice/SportsTools/issues/410)). For room on reserve his tag now
  has to cover the first week the pickup can play in that counts, so the weeks that count nothing
  are passed over (`idle` in `waivers/tags.py`). That holds in the week before the bye as well, once
  its games are over and the standings have the results, before which the bye is not known. Without
  it the move names a drop, or is not listed. The line on a roster that locks goes by this week, as
  at any other time, since a claim made during the bye can run while the tag holds. Both are
  Claude's choices.
- A bid for a move that adds nothing this season is $1. Where the lineup had no points to set it
  against, it was half of the budget left, or all of it in the league's last week.

How `values` and `trade` go by it. That they do is the owner's choice, and the rest is Claude's:

- `values` counts the weeks that count for the owner's team, for every player and the replacement
  player alike, so on a bye a value is what a player is worth to that team. The page names the
  weeks counted and says which is left out.
- A team with no week left that counts gets no values outside a dynasty league, and the reason in
  place of a table of zeros. In a dynasty league it gets those of the seasons after this one
  alone, laid out as between seasons (`worth.later_alone`).
- What a player is worth after this season is the same whichever weeks count, in `values`, in a
  trade and in the later values the waiver wire takes. His points a game still come from every
  week left, up to the league's last.
- In `trade` each team counts its own weeks, in its points, its drops and its pickups, and the
  page says what is left out for either. The values beside the trade are the owner's team's.
- Outside a dynasty league a trade for a team that is out gets the reason and no verdict. One with
  such a team gets its verdict for the owner's team, and "nothing that counts" for the other.
- In a dynasty league a team that is out, either of the two, is judged as between seasons: on the
  later values alone, at the same margin of 60 points, with no lineup looked at and nothing
  counted for a spot the trade frees. A player whose game this week has started is not the drop
  for it, as he is not for a waiver move.
- This week's matchups and the winners' bracket are read once for a league, for both teams of a
  trade too, and no more projections are run than before.

All three were tested with made-up leagues. On 85 of them, of each of Sleeper's league types and
with teams in, on a bye and out, the values and the trades were those of the version before
wherever every week counts for the teams in them, and the later values and the reviews' worth
today were everywhere. No result from a real league is recorded here.

On 2026-12-31 a pickup who has played this week could drop a player who has played too
([#392](https://github.com/JustinGOrefice/SportsTools/issues/392)). Before, nobody whose game had
started was named as a drop, so from Sunday night until Sleeper's week moved on a full roster whose
players had all played got no move, and one with a few still to play got a drop dearer than it had
to be. How it works:

- A pickup whose own game this week has started is on waivers until the league's clear day, in
  Sleeper's example early on the Wednesday, as the rules above on a pickup who has played take it.
  Nobody is locked then, so for him a player whose game has started can be the drop too. A player
  ruled out by injury, or with no projection, still never is.
- The drop is made when the claim runs, so he plays for the team this week: the move counts from
  next week on, for the pickup and the drop alike, and changes nothing in this week's lineup. That
  holds for a drop yet to play as well, whom a move for such a pickup took out of this week's lineup
  before.
- The move's reasons say so: "His game this week has started, so he is on waivers until your
  league's clear day, often early on the Wednesday after this week's games. This is a claim for
  then, and Scrub is dropped then too, so both count from next week on." With an open spot and no
  drop the reason is as it was.
- A move below such a claim is counted with its drop still on the team this week, so it cannot
  start in a slot he is locked in. No two moves name the same drop, as before, and each bid is still
  worked out from the whole budget, at most half of it outside the league's last week.
- For a pickup yet to play the rule is as it was: nobody whose game has started is the drop. Among
  the free agents looked at, one yet to play no longer counts against one who has played with as
  many points, since the second can drop somebody the first cannot.
- The settings that look to say whether a league holds those who have played until a clear day
  (`waiver_day_of_week` and `daily_waivers`) are still not read, as above.
- The list of stashes for a dynasty team with no week left that counts (`waivers/stashes.py`) still
  never drops a player whose game has started, as #392 named only `targets.py`. That is
  [#425](https://github.com/JustinGOrefice/SportsTools/issues/425), filed and not built.
- The issue also raised Sleeper's `bench_lock`: where it is off, a bench player who has played
  could perhaps be the drop for any pickup. It is not documented, the issue leaves it to settle
  first, and it is not built.
- Made-up teams in the tests: a full roster whose players have all played gets on Sunday night the
  move it gets on Friday, with the drop made on the clear day. No result from a real league is
  recorded here.

### Phase 4: Web app

- A FastAPI service exposes the engine. A React and TypeScript front end in `web/` is built as
  a PWA.
- Screens: an all-leagues dashboard, a league page with lineup and waivers, and settings.
- Data starts in SQLite and moves to Postgres only if the tool gains more users.
- A login protects the deployed app, since it will hold the bet log and bankroll.
- Scheduled jobs refresh players and projections. A weekly digest and a pre-kickoff alert go
  out by email or web push.
- Hosting starts on a free tier. Scheduled jobs can run from GitHub Actions until notifications
  need an always-on service.
- Adding `web/` means adding JavaScript jobs to CI and an npm entry to Dependabot.

Built so far, on 2026-12-11, in `src/sportstools/api/` and `web/`, with `scripts/serve.sh`
to build and run it:

- The service answers the dashboard, one league's lineup and one league's waivers as JSON
  under `/api`. It calls the same functions as `start-sit` and `waivers`, which moved to
  `weekly.py` so the two share them, and it takes the reports' wording and notes from the
  engine, so the pages and the command line cannot drift apart.
- The front end has the all-leagues dashboard, the league page with its lineup and waivers,
  and a read-only settings page. It is a PWA in form: a manifest, icons drawn for this
  project and a service worker that keeps the pages but never an answer from `/api`.
- At first it ran on the owner's computer only. The service has no login, so it listens on
  `127.0.0.1` unless told otherwise, refuses requests for any other host name, and warns
  when it is opened to a network. The pages load nothing from outside the service.
- At this point the service only read Sleeper and nflverse and stored nothing of its own,
  so there was no database. The second part, below, added the betting pages and a SQLite
  file for the backtest's runs.
- CI lints, type-checks, tests, builds and audits the web app inside the two jobs the
  ruleset already requires, and Dependabot watches `web/package-lock.json`.

A second part followed on 2026-12-11:

- Screens for the commands that had none: promotions, smart bets, the bet log with its
  bankroll rules and year's record, and the backtest's results with the calibration chart.
  Each shows the report module's own lines, so a page says what the terminal says. The
  work behind `promos` and `smart-bets` moved to `betting.py`, and the backtest's to one
  function, so the command line and the service run the same code.
- Opening a page never spends credits of The Odds API. The pages show the prices last
  read, by the app or the command line, for up to 24 hours, with when they were read and
  each price's age. Only a button reads new ones, it says what the read costs first, and
  prices under 10 minutes old are reused. This is stricter than fetching when a page is
  opened, which Phase 5 describes, because a page is opened far more often than a command
  is run.
- A week picker on the leagues and league pages.
- Installing: the settings page says how, and offers a button where the browser does. A
  browser that makes such offers but has not made one is told apart, with the reason
  ([#69](https://github.com/JustinGOrefice/SportsTools/issues/69)).
  `serve` takes `--tls-cert` and `--tls-key`, because a phone installs an app only over
  https. The certificate is the owner's to provide; `scripts/phone-cert.sh` makes one, as
  [the Web App guide's phone-install instructions](wiki/Web-App.md#on-a-phone) describe
  ([#73](https://github.com/JustinGOrefice/SportsTools/issues/73)).
- SQLite, for the one thing the app stores: backtest runs, kept in the user data
  directory, outside the repository, so the Backtest page can show the last one. The
  `backtest` command keeps its runs there too.
- The service has three requests that do something: two read prices and one runs the
  backtest. Each answers only a POST carrying a header that another website cannot send.
- With no login, the betting pages were off whenever the service listened beyond the
  owner's computer, unless `--betting-on-network` was passed. The login of 2026-12-19,
  below, replaced that switch.

A notice followed on 2026-12-11, which
[#11](https://github.com/JustinGOrefice/SportsTools/issues/11) asks for before this phase:
under every page the app says that this is a personal project, that it is not affiliated
with Sleeper, FanDuel, DraftKings, the NFL or nflverse, that nothing in it is betting
advice, that sports betting is for people aged 21 and over, and where to call for help.
The README has carried the same notice since Phase 0. The words are the service's, at
`/api/notice`, so the front end makes none up, and a test holds them to the README's. The
app asks for them when it opens, and again every few seconds while the service does not
answer. Until it does, the app shows no notice of its own.

A Matchup tab followed on 2026-12-11, beside the league page's Lineup and Waivers tabs. The
service answers `/api/leagues/{league_id}/matchup` from the same function as `matchups`,
and the report module gives it the headline, the notes and each starter's label, so the
tab and the terminal say the same. The tab shows the chance to win as set and with the
changes, the changes themselves, the riskier or steadier choice, and both teams' starters
with their points, spreads and labels. It takes the week picker's week, and a league
skipped by the command shows the command's reason. It was drawn in a headless browser at a
phone's width against the owner's leagues: a league with a matchup and a league in which
the owner has no players, which showed that reason once. No result of that run is recorded
here. In a playoff round over two weeks it shows the chance to win the round, with the
other week's score, from 2026-12-12
([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)).

An Exposure page followed on 2026-12-11, beside the leagues in the main links. It shows
what `sportstools exposure` prints, from `/api/exposure`, with the report module's own
lines as an outline, and takes the week picker's week. It reads the bet log, so when the
betting pages are off it leaves the bets out and says so.

An Alerts page followed on 2026-12-11, beside the leagues in the main links. It shows what
`sportstools alerts` prints, from `/api/alerts`: each league's alerts with the bench
players who could take the slot, or the command's reason for a league it skips, with the
report module's heading and notes. A slot that will not score is marked apart from a
questionable starter, and each league's name leads to its lineup. The overview counts
each league's alerts, so the leagues page shows them beside the start/sit summary. Both
take the week picker's week. It was run against the owner's leagues on the Friday of week
14, for that week and the next: neither had an alert, and the page said so in the
command's words, with the command's reason for a team without players. The alerts were
drawn at a phone's width over the made-up league, and that showed a fault on the leagues
page, fixed the same day: each league's card had a tall gap under its name, from a style
meant for a name beside a slot. No result of that run is recorded here.

A Playoffs tab followed on 2026-12-11, beside the league page's other three. The service
answers `/api/leagues/{league_id}/playoffs` from the same function as `playoffs`, and the
report module gives it the headline, the table's rows, the cautions and the notes, so the
tab and the terminal say the same. The tab shows the chance to win the title and the next
match on the way, and each team that can still win it in a table with its chance to reach
the final and to win it. It has no week picker, because the command has no `--week`: it
always looks ahead from the week it is now. A week chosen on another tab stays in the
address, so going back to that tab keeps it. A league skipped by the command shows the
command's reason. It was run against the owner's leagues on the Friday of week 14, and
each league's answer matched the command's lines word for word. It was drawn at a phone's
width for a league in a first round of two weeks and for one whose bracket left the
owner's team out. No result of that run is recorded here.

The tab gained the chance to make the playoffs the same day, above the chance to win the
title, with a table of every team's record, points and chances. It was drawn at a phone's
width for the owner's league in its last regular-season week, which showed the table a
column wider than the screen; its gaps were narrowed the same day so that every column
fits. No result of that run is recorded here.

The tab gained the bracket on 2026-12-17, after the owner's test of week 14 found that it
only showed the owner's own next match, and nothing once the owner's team missed the playoffs
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). Under the table it lists
every match on the way to the title, every team's, with its result, Sleeper's points so
far and each team's chance to win it, as `sportstools playoffs` prints them. A team outside
the bracket, or knocked out of it, now sees the bracket and the table too, where the tab
used to say only that the team was not in it. It has only been tested against made-up
data so far.

A Review page followed on 2026-12-12, in the main links, for the first part of
[#74](https://github.com/JustinGOrefice/SportsTools/issues/74). It shows what
`sportstools review` prints, from `/api/review`: in each league, the season in a few
sentences, the table week by week and what the tool's lineup and the best one would have
changed, with the report module's own lines, the reason for a league it skips and the
note that one season is too few calls to judge the percentages by. It reviews the latest
season the owner has leagues in, every finished week of it, and offers the other seasons
and each finished week alone. A week that is over on the weekly pages, which only named the
command until then, links to that week's review, and a season that is over to the whole
season's. It was run against the owner's leagues the same day: the answers for the latest
season, for 2025 and for one week alone matched the command's lines word for word. Drawn at
a phone's width, the table week by week was wider than the screen; its gaps were narrowed
so that only the result needs a scroll. No result of that run is recorded here.

The second part followed the same day: Draft, Trades and Waivers tabs beside Lineups, from
`/api/review/draft`, `/api/review/trades` and `/api/review/waivers`. Each shows what its
command prints: a card for each draft, trade or waiver move with its sentences and tables,
and the league's summary, the keeper note and the notes. The report modules now build each
table row from its cells, and the command's text from the same cells, so the tabs and the
terminal cannot drift apart. A season picked stays as the tabs change. They were run against
the owner's leagues of 2025 and 2026: every line and row of each answer is in the command's
output, and every line of the output is on the page. Drawn at a phone's width, the draft's
and the moves' tables showed a sentence wrapped a word to a line; that column was widened,
so the table scrolls sideways to it instead. No result of that run is recorded here.

The HTML report that [#74](https://github.com/JustinGOrefice/SportsTools/issues/74) asked
for "if it costs little more" followed the same day: `sportstools review --html FILE`, and
the same for `review draft`, `review trades` and `review waivers`, writes the review as one
page laid out as the Review page is. The draft's, trades' and moves' sections and tables
moved from the service to `review/layout.py`, and the reading of indented lines as an
outline to `outline.py`, so the web app and the HTML pages are built from the same parts.
The four pages were written for the owner's leagues of 2026: each line the command printed
is a line of its page, and each table row a row. At a phone's width the draft's player and
the sentence in a table's last column wrapped a word to a line, so both were given a
minimum width. No result of that run is recorded here.

A login followed on 2026-12-19
([#68](https://github.com/JustinGOrefice/SportsTools/issues/68)). On the owner's
computer the service still asks for no password. On any address other devices can reach,
it asks for one:

- `serve` will not start on such an address without https (`--tls-cert` and `--tls-key`)
  or without a password, so the password never crosses the network in the clear.
- `sportstools password` asks for the password twice and writes only a hash of it to
  `.env`, as `SPORTSTOOLS_PASSWORD_HASH`. The hash is scrypt with N = 2^17, r = 8 and
  p = 1, the least OWASP's password storage advice gives for scrypt, which takes about half
  a second to check, from Python's standard library, so no package was added. The password
  is never kept, logged or sent back, and takes 12 to 1,024 characters.
- Every answer under `/api` then needs a session, but for logging in and out and the
  notice. The web app's own files load without one: they hold no data, and the login page
  is part of the app, which shows it when any request answers 401.
- A session is a random token in a cookie that is `HttpOnly`, `Secure` and
  `SameSite=Strict`, with the `__Host-` prefix, and it lasts 30 days. The SQLite file keeps
  a hash of each token, so the installed app stays logged in when the service starts again,
  and logging out ends the session even for a copy of the cookie. When the file cannot be
  changed at that moment, the service refuses the session until it stops, tries the delete
  again, also as it stops, and says so on the login page. A new password ends every session.
- After five wrong passwords in a row, each one makes the next try wait twice as long, from
  a second up to 15 minutes, and tries are checked one at a time, so a device on the
  network can try about a hundred a day at most.
- The betting pages follow the login, so `--betting-on-network` is gone: on the owner's
  computer they answer as before, and on a network after the login.
- The settings page says until when the device is logged in, and has a Log out button.
- The POST header, the host check and the rule that the pages load nothing from outside
  the service are kept.

Left out so far: settings that can be changed in the app, and adding, settling and closing
bets in the app and the promotions form of Phase 5, which the login was waiting on and which
followed on 2026-12-19 and 2026-12-20 (below); the bet log and the promotions in SQLite,
which stay in their files while the command line writes them; and scheduled jobs that
refresh players and projections, the weekly digest and the pre-kickoff alert
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). One job runs on its own
since 2026-12-18: `bets close --watch` reads closing prices near each kickoff, on the server
since 2026-12-21, as Phase 6 records. The pre-kickoff alert followed on 2026-12-21, then the
weekly digest and the player list's daily fetch, as the end of this phase records.

On 2026-12-22 the owner settled two of these. Settings that can be changed in the app are
not needed: they stay in `.env`, and the bankroll rules stay read-only in the app. And the
bet log, the promotions and the bankroll rules stay in their files, which the log's lock,
the backups and the bet log's history build on, so #6's SQLite box is met as it is worded.

Adding and settling bets followed on 2026-12-19
([#149](https://github.com/JustinGOrefice/SportsTools/issues/149)), the first of the
writes the login was waiting on:

- The Bets page has a form that logs a bet placed, with the fields of `bets add`, and a
  form under each open bet that settles it, with the results of `bets settle`. Both answer
  with what the command prints, and the page reads the log again.
- `bets add` and `bets settle` now run one function each, which the service calls too, so
  the checks and the words are the command line's. A game named by a team is looked up at
  The Odds API, which costs no credits, as `bets add --game` does.
- The page settles only a bet that is still open, so a page loaded before a bet settled
  cannot change it again. `bets settle` can still correct one. Since 2026-12-22 the page
  changes a settled bet's result too, with a reason, against the version of the bet it
  showed, as the end of this phase records.
- A value the service cannot use, such as odds typed in words, is refused in words that
  say which and why, on every path, where FastAPI's list of errors used to go back.

Left out: matching a bet or a parlay's leg to its game later (`bets link`, `bets leg`) and
reading closing prices with a press (`bets close`), which both followed (see below), and the
other writes of [#6](https://github.com/JustinGOrefice/SportsTools/issues/6). The forms were tested over
made-up bets, and have not yet been used against the owner's log.

On 2026-12-20 the owner opened them on an Android phone, over https on the home network,
with the service writing to a scratch log. Two things came of it:

- Chrome closed as the time chosen for when the bet was placed was confirmed, before the
  bet was sent. That box held a day and a time together, whose picker Chrome on Android
  draws itself. Each day and each time now has a box of its own, which open the phone's
  own date and time pickers.
- A game outside the NFL could not be looked up, since the form had no sport and the
  lookup defaults to the NFL, as `bets add` did on 2026-12-11. The form now names the
  sport, from the NFL, college football, the NBA, college basketball, the NHL and MLB, and
  the service takes any sport `--sport` does.

Some refusals the form showed were written for `bets add` and named its options, which
mean nothing on the page: a line left empty asked for `--point`, a time placed with no day
was called no date or time for `--placed`, and a game that could not be matched pointed to
`--event`, `--placed` and `--kickoff`
([#153](https://github.com/JustinGOrefice/SportsTools/issues/153)). Of the two fixes the
issue gave, the owner chose that the engine take those names from its caller, over wording
that names no field. Since 2026-12-20 the command line's refusals are word for word as they
were, and the form's name its boxes: Line, Day placed, Time placed, Day of the game, Kickoff
time, and In my own words for the game. A time typed with no day is refused on the form for
the day it lacks. A refusal that names no field is the command line's on both, and a test
checks that each box a refusal names is on the form.

The checks of the bet itself still named the log's columns on both, and a value the
service's request refused was named by its JSON key, in pydantic's words: "boost: Input
should be greater than 0", or "boost_cap caps a boost: give the boost too"
([#158](https://github.com/JustinGOrefice/SportsTools/issues/158)). The owner chose plain
words that fit the command line and the page alike and name no option or box. Since
2026-12-20 each problem is a sentence of its own that says which value is wrong, such as
"The stake is a number of dollars, more than 0." or "A boost cap needs a profit boost.",
whether the request's checks refuse the value or the bet's (`bets/checks.py`). A check with
words of its own, such as that American odds are at least +100, keeps them. The bet log's
reader still names its columns, since its answer is read beside the file, and the service's
other paths name the value they refused, as before.

The promotions form of Phase 5 followed on 2026-12-20
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), so a promotion that shows
up in a book's app on a phone can be entered there:

- The Promotions page has an **Add a promotion** form with a box for each setting of
  `promos.toml`, and the boxes change with the kind: an amount for a bonus bet, a boost
  and a stake for a profit boost, a boost for each number of legs for a parlay boost that
  grows with them, a competition for a futures bet, and so on. The service takes the
  settings by their names in the file (`promos/entry.py`), writes them as a `[[promotion]]`
  table and reads that text back through the file's own checks, so what is checked is what
  the file will say. Every promotion in `promos.example.toml` reads back the same way.
- The table goes at the end of the file, which is made if there is none. The promotions
  that are over are taken out, and every other line already there stays as typed. The file
  is written beside itself and then over itself, as pruning writes it, and only when it then
  reads as the promotions left and the new one.
  A promotion that is over already, or that has the name of another still on offer, is not
  added: the same-game checks find a promotion by its name.
- Under each promotion, **Remove** takes it out of the file after asking, with the comment
  lines just above it, as pruning takes out one that is over. Using a promotion is the
  owner's to say, since the tool never sees the book's account.
- A refusal names the form's boxes, as the Add a bet form's do (#153): "Fill in Amount, in
  dollars.", "Shortest odds are longer than Longest odds." Each check of a promotion as a
  whole now has an error kind of its own (`promos/models.py`), which the file's refusals
  word as before and the form's word by its boxes (`api/promo_form.py`). A test checks that
  each box named is on the form and that each kind has its words.
- A problem in a boosted price in the file was placed under `boosted_price`, as in
  "promotion 1 (A): boosted_price: a boosted price needs its game", because the list of
  kinds the file's refusals leave out of a place had missed it. The list is now read from
  the kinds themselves.
- With no promotions file, the page says the form makes one, where it pointed to `--file`,
  which only the command line has.

Left out: changing a promotion already entered, other than by taking it out and adding it
again; a promotion entered on the command line other than in the file; and a check that its
markets are on the Pennsylvania markets list, which the report makes when it reads prices.
The form was drawn at a phone's width over a scratch file, and has not yet been used against
the owner's promotions.

Matching a bet to its game from the Bets page followed on 2026-12-20
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), so a bet logged on a phone
in the owner's own words can still get a closing price:

- Under an open bet in the owner's own words, **Match to its game** looks the game up by a
  team's name, as `bets link` does, and under a parlay **Match leg** matches its next leg,
  as `bets leg` does. The game is looked up for no credits. `bets link` and `bets leg` now
  run one function each, which the service calls too, as `bets add` and `bets settle` do.
- The engine says which bets have something left to match and what the form asks for
  (`bets/commands.py`, `to_match`): the line or the player a bet was logged without, and
  a parlay's count of legs until it is known. A bet whose game has kicked off and a market
  that never gets a closing price are offered no form, since matching would give them none.
  Until 2026-12-28 a same-game parlay and a parlay with a leg whose game started unread were
  offered none either. Their legs left unmatched then kept the exposure view and the stake
  limits of the smart bets from counting them on those games, so an open parlay is now
  offered its next leg until every one is matched.
- A refusal names the form's boxes, as the Add a bet form's do (#153): "Fill in Pick with
  one of the teams.", "Fill in Legs with how many legs bet #2 has". The command line's are
  word for word as they were, and a test checks that each box named is on the form.
- What adding a bet on the page says about matching it now points to the form under the
  bet, where it named `bets link` and `bets leg`.

Left out: reading closing prices with a press (`bets close`); naming a prop's player once
the bet is matched (`bets player`); and the wording that still names `bets link` and `bets
leg` where the command line and the page share it, in the log's closing-line summary and a
parlay's count of legs matched. The forms were drawn at a phone's width over a scratch log
and have not yet been used against the owner's log.

Reading closing prices and naming a prop's player from the Bets page followed on 2026-12-20
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), with the page's own words
for each step it names:

- **Closing prices**, above the bets, says which open bets and legs kick off in the next 60
  minutes, or which is next. **Read closing prices** reads them, as `bets close` does, and
  **Read closing prices with props** reads the player props as well, as `bets close
  --props` does (renamed **Read all closing prices** on 2026-12-21, when it took in
  alternate lines too, as Phase 5 records). Each button says what its read costs first,
  and prices under ten minutes old are reused at no cost, as on the command line. `bets
  close` now runs one function, which the service calls too, and the service holds the log
  while it reads.
- Under a prop matched to its game without its player, **Name its player** names it, as
  `bets player` does. The engine says which bets get the form (`bets/commands.py`,
  `player_to_name`), and the service names no other, so a page loaded before a bet settled
  or its player was named cannot change it. `bets player` can still rename one, and so can
  Correct bet since 2026-12-23. `bets player` now says, for an open bet, how it gets its
  closing price, as `bets add` and `bets link` do.
- Lines that the command line and the page share name each step as the place they are
  read in has it (`bets/steps.py`): the closing-line summary, a parlay's count of legs
  matched, what a read of closing prices left unread, and what a bet added or matched
  needs next. The page names its buttons and forms, the Exposure page the Bets page, and
  the command line its commands, word for word as before. A test checks that each button
  named is on the page.

Left out: the year's record, which still names `bets settle` for a bet still open; the
notice before a log exists, which names `bets add`, `bets import` and `--file`; and the
Promotions page's line on a price not worth taking, which names `bets add`. The page reads
closing prices only when a button is pressed: `bets close --watch` still reads them near
each kickoff, on the server since 2026-12-21. The page was drawn at a phone's width over a scratch
log, and has not yet been used against the owner's log.

The three messages left out followed on 2026-12-20
([#169](https://github.com/JustinGOrefice/SportsTools/issues/169)), each now in the page's
own words. The year's record sends a bet still open to its Settle form on the Log tab (a
`settle` step in `bets/steps.py`). The notice before a log exists says Add a bet makes the
log, and still names `bets import`, which has no form; the service takes no `--file`. The
Promotions page sends a price no longer worth taking to Add a bet on the Bets page. The
command line says each as before. The league pages name commands in the same way, which
[#170](https://github.com/JustinGOrefice/SportsTools/issues/170) tracks.

The league pages followed the same day
([#170](https://github.com/JustinGOrefice/SportsTools/issues/170)). Where the command line
names `sportstools backtest`, the estimates notes on a league's Lineup, Waivers, Matchup and
Playoffs tabs and on the Review page name the Backtest page, whose run with its defaults
checks what those notes describe. The alerts name the league's Lineup and Waivers tabs, and
the Review page's note on the tool's lineup names the Lineup tab. A week that is over no
longer names `sportstools review` on a page, which links to that week's review beneath it.
The places are in `places.py`, as `bets/steps.py` has them for the betting pages, and the
command line says each as before. Still named on a page: the Exposure page's note on a
prop's player names `--player` and `bets player`, which the Bets page now has a form for.
The trade and values notes name `sportstools backtest` too, but reach no page yet.

The Exposure page followed the same day. Its notes name each league's Lineup tab and the
league's Matchup tab where the command line names `start-sit` and `matchups`. The note on
a prop's player sends one logged without its player to the Bets page, where Match to its
game or Name its player gives it one until its game kicks off, and names
`sportstools bets player` only for after kickoff, which the page had no form for until
Correct bet, on 2026-12-23. The command line's notes are as before.

The trade analyzer came to the web app the same day
([#148](https://github.com/JustinGOrefice/SportsTools/issues/148)), as a Trade tab on the
league page:

- `GET /api/leagues/{id}/trade` answers with your players and each other team's that has
  any, named as the reports name them. Once the address names players on both sides, by
  Sleeper id with `give` and `get`, it adds what `sportstools trade` says of the trade: who
  it is with and over which weeks, the verdict, each team's figures week by week with its
  drops and pickups, and the players' values as a table. The terminal and the page take
  each line from the same functions in `trades/report.py`, and the terminal prints as before.
- A trade that cannot be looked at, such as one naming a player who has since changed
  teams, answers with the engine's reason and the rosters, so the page keeps its form. An
  address with players on one side only is told to pick both.
- The tab picks the team, then the players on each side, and puts them in the address. It
  reads nothing it would not read to show the league's other tabs, and costs no credits.
  Its notes name the Backtest page, as #170's do.

Left out: `--seasons`, so a dynasty league counts every season the players are projected
to play. The tab was drawn in Edge at a phone's width, served over the made-up league, and
has not yet been used against the owner's leagues.

The player values followed the same day
([#178](https://github.com/JustinGOrefice/SportsTools/issues/178)), as a Values tab on the
league page:

- `GET /api/leagues/{id}/values` answers with what `sportstools values` prints for the
  league: what the values cover, the replacement levels, your players' values, how many of
  your players have none, and the league's most valuable players with who has each, as
  tables. `top` says how many of them to list, 20 unless the address asks for more, and the
  answer says how many players have a value. The terminal and the page take each line, row
  and title from the same functions in `values/report.py`, and the terminal prints as
  before but for one change: asked for more players than the league values, the title
  counts those listed rather than those asked for.
- The tab lists 20 more at a time, up to every player with a value, and keeps how many in
  the address, so a reload or a new week shows the same. Narrower than 40rem, as on a
  phone, each player is a block: the player on a line of his own, with his rank and who has
  him in the ranked list, then his figures three to a line, each after its title, so that
  even a dynasty league's seven figures show without scrolling sideways. The owner asked
  for that on 2026-12-20, after the first version scrolled them.
- Its notes name the Backtest page, as #170's do. Like the Trade tab, it counts every season
  a dynasty league's players are projected to play, since `--seasons` is a cap the owner
  sets on the command line and not needed for the full value. It reads nothing the
  league's other tabs would not, and costs no credits.

The tab was drawn in Edge at 390, 640, 641 and 1024 pixels wide, served over the made-up
league as a dynasty league and as a league of one season, with nothing to scroll sideways
at any of them. It has not yet been used against the owner's leagues.

Hosting followed the same day
([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)). The owner chose to share
NoNews's server, at a subdomain of nonews.dev that only the owner can reach, and to keep
everyone else out with client certificates at NoNews's Caddy, which the server already runs,
rather than with Tailscale:

- `sportstools serve --behind-proxy` serves a proxy that serves https: no certificate of its
  own, the device's address and scheme from the proxy's headers, and the password asked for
  on any address, since the proxy may be on the same machine.
- `Dockerfile` builds the web app and the service into one image, run by a user of its own,
  with the bet log, promotions, bankroll rules, store and cache in a `/data` volume.
  `deploy/compose.yaml` runs it on a network shared with Caddy alone, with no port
  published, and a project name of its own, since NoNews's is also in a folder named
  `deploy`. Its memory is held to 768 MB, twice the measured peak.
- `deploy/caddy/sportstools.caddy` is the site. Caddy asks each device for a certificate
  signed by the owner's CA and refuses one without in the TLS handshake; with client
  authentication on, Caddy also refuses a request whose Host differs from the name it
  connected to, so NoNews's names are no way around it. NoNews's Caddyfile imports the site
  from this folder ([NoNews#360](https://github.com/JustinGOrefice/NoNews/pull/360)), and
  until its hostname is set the site has a name nothing can reach, since a client
  certificate cannot go on the plain-http stand-in NoNews uses for a site that is off.
- `deploy/client-certs.sh` makes the CA, with its key under a passphrase, and each device's
  certificate as a `.p12` that phones read (SHA-1 and triple DES, as some refuse the newer
  defaults), on the owner's computer only.
- A `deploy` job in CI builds the image, checks the compose file, and runs the image behind
  `caddy:2` with the real site: no certificate and a stranger's are refused, the owner's
  gets the app, the bets wait for the password, and the health check passes. It deploys
  nothing. Since 2026-12-27 it is named `Deploy test` and is a required check, as the owner
  chose.

Tried on the owner's computer before CI: Caddy 2.11.9 with the site in front of the
service, where no certificate and another CA's were refused in the handshake and the
owner's reached the app and its login; and the script with OpenSSL 4.1 (Git Bash) and 3.0
(Ubuntu).

Deployed the same day. The owner added the subdomain's DNS record, and the site was turned
on in NoNews's Caddy, which restarted alone, with NoNews's sites answering afterwards. On
the live site no certificate and another CA's were refused in the handshake, a request
naming NoNews's API on the same connection got a 421, and the owner's certificate reached
the app, where the bets waited for the password. The owner then logged in, and installed
certificates on an Android phone and two computers. No iPhone was set up, so its
home-screen app is still untried.

Backups followed on 2026-12-21
([#182](https://github.com/JustinGOrefice/SportsTools/issues/182)), as NoNews's are:

- `sportstools backup` puts the bet log, the promotions and the bankroll rules in one
  archive named for the time in UTC, written beside that name and renamed so that it is
  never seen half written, and deletes those older than 7 days, except the newest. The
  store and the cache are left out, as both can be made again.
- On the server a `backup` service runs it with `--nightly`: once a day after 03:00 UTC,
  and at once for a day it missed while it was down.
- `backup-offsite` copies each new archive every hour to NoNews's bucket, under
  `sportstools/`, never over one already there, and the bucket's 30-day lifecycle rule
  deletes it. Only the copier gets the bucket's keys, from `deploy/offsite.env`.
- CI runs both services from the compose file, with rclone's own S3 server in place of the
  bucket: a made-up bet log's archive reaches it, and holds the log.

The closing-price watch followed the same day
([#183](https://github.com/JustinGOrefice/SportsTools/issues/183)). A `close-watch` service
runs `bets close --watch --props` from the same image and volume, with player props, as the
owner chose. The web service and the watch then change the log from two processes, so each
change holds a lock on `bets.csv.lock` beside the log from its read to its write
(`bets/lock.py`): `fcntl.flock` on the server, `msvcrt.locking` on Windows. A change that
waits ten seconds for another says the log is busy and changes nothing, and the watch tries
such a write again a minute later. No change holds the lock while it asks The Odds API, as
props are read a game at a time: prices are mapped onto the log as it is once read, and a
link or a leg is refused if its bet changed while its game was looked up. Since 2026-12-22
CI runs the type check and the tests on Windows too, a required check the owner chose, so
the `msvcrt` half is checked on each pull request as the `fcntl` half was.

A change by hand to a file in the volume takes no lock, so since 2026-12-21 the
[Hosting guide](wiki/Hosting.md) gives the steps for one: stop what writes the file (the
service and the watch for the bet log, the service for the promotions, nothing for the
bankroll rules), make a backup, copy the file out and edit it, send it in beside the file,
check that the copy reads, rename it over the file, and start them again. The watch reads no game that kicks
off while it is stopped, so the bet log is changed away from a kickoff with an open bet.
The owner chose that day to keep the bankroll rules read-only in the app, so these steps
are how they change. The checks were run on made-up files, and the steps have not yet been
tried on the server.

An update of the server refreshes its container images too since 2026-12-31
([#405](https://github.com/JustinGOrefice/SportsTools/issues/405)). Until then it never
pulled a newer rclone, nor made sure of the newest Python and Node. The
[Hosting guide](wiki/Hosting.md)'s command now pulls and builds first, and starts anything
again only once both went through. CI's `Deploy test` runs that pull and build. Dependabot
raises uv in the `Dockerfile` and rclone in the compose file, and the owner merges those, as
updates to GitHub Actions: an image is new code beside the owner's data, and Claude's review
skips Dependabot's pull requests. Python and Node are raised by hand, with the versions the
rest of the project uses. The command's steps were first run on the server that evening.

Since 2027-01-01 uv and rclone are pinned to their images' digests, beside the full version
([#467](https://github.com/JustinGOrefice/SportsTools/issues/467)). Neither builds a release
again, so a pin keeps nothing away, and rclone's image is given the keys of the bucket.
Python's and Node's are not pinned. Docker builds them again under the same tag with Debian's
security fixes, and since May 2026 Dependabot's code can leave out a change of the digest alone
(dependabot-core's #15103; whether GitHub has turned that on is not documented). Pinned, such a
fix could wait for the next release. Not pinned, each update of the server brings it.

The same day the compose file came to limit what each container can do
([#491](https://github.com/JustinGOrefice/SportsTools/issues/491)), should something go wrong
in one. No way to misuse the setup without these limits was found.

- Each container can write only to its volumes, has none of the rights Docker leaves root in a
  container, and can gain none. `backup` also has a small `/tmp` in memory, where the Hosting
  guide unpacks a backup brought from the bucket, and `backup-offsite` keeps root's right to
  read files of another user's, as the backups are.
- Each watch is given only the settings it reads, by name, so none has the login's password
  hash. Only the web service is given the whole `.env`, which did not have to change.
- uv installs the service as the image is built, and is not in the image.

CI's `Deploy test` runs every service so, the web service too, and checks the limits in the
running containers. The server runs with them since 2027-01-01.

On 2026-12-11 the service was built and run against the owner's leagues, the example
promotions, and the owner's bet log and bankroll rules. Every path under `/api` answered, and each
answer said what the command line had just printed: the lineup's changes with their
coin-flip marks, the note for the team that is out of its league in place of waiver
targets, the promotions with their warnings from the prices last read, the smart bets, the
bet log, the bankroll and the last backtest run. Opening the pages cost no credits. The
built app carries the notice. No answer of that run is recorded here.

That run asked the service for its answers and did not draw the pages.

The owner looked through the app in Chrome on a computer on the evening of 2026-12-11.
"Refresh from Sleeper", "Read prices" and "Run the backtest" worked, and the app installed
from the address bar. One fault showed, fixed the same day: a week picked from before this
one showed today's lineup in that week's games, all over, with changes to make to it,
because each lineup is read as it is set now. The week picker now lists this week and the
later ones. The service and the six weekly commands refuse an earlier week, and an earlier
season, and point to `review`, which grades the lineups that were set.

Since 2026-12-23 the end of the season has an answer too
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)). Until then every weekly
command, page and watch took Sleeper's week as a week of the regular season. What Sleeper
sends after week 18 is not documented, nor known here before mid-January 2027. With week 1
again, a trade or a player's value would have been counted over the weeks just played. With
week 19 or 0, every command would have stopped with an error, and most offered another week
where none was left. `week_now` in `weekly.py` now reads Sleeper's season type first, and its
week only during the regular season:

- After week 18 each command and page says that the regular season is over and points to the
  season's review by its number, also once Sleeper's leagues are 2027's and the owner has none
  yet. An explicit week or season that is over gets the same answer.
- In the preseason, whatever week Sleeper gives, and once the next season's schedule is out,
  they look at its week 1. Until the owner has a league in it, the last season is named.
- It is read before the leagues and the statistics, so the answer never waits for statistics
  that a new season does not have. During the regular season nothing more is read than before,
  and week 18 behaves as it did. The season is then the NFL's own, so week 18 still shows
  2026's leagues if Sleeper's have moved on to 2027's by then.
- The server's alert and digest watches say it in one line, send nothing, and read the week
  again every 30 minutes, as they did in a week without games.

It was tried on made-up data for each week Sleeper might send. Sleeper's documentation lists
three season types, pre, regular and post. Between seasons the made-up data tried "off" and
other words: `week_now` reads any other type through the schedule, so such a word does not
matter to it. It does take it that Sleeper says regular, with a week from 1 to 18, only from
the regular season's week 1 until it leaves week 18, pre only while the next season, its own or
its leagues', has its schedule out and has yet to begin, and post only while the season it
gives is the one just played. Its week may count the preseason's own weeks, so in the preseason
it is not read. None of this is documented, and no answer of Sleeper's from outside the regular
season has been seen yet. What it does send is to be looked at about 2027-01-12, and again in
the offseason.

A dynasty league's values and trades followed the same day, on the command line and on the
league page's Values and Trade tabs: they go on between seasons, and count only the seasons to
come, as "Player values" records. Every page that has no week to look at still says so. The
Leagues page then links to the dynasty leagues, and an address from before a league was renewed
shows the renewed one.

Waivers in week 18 followed the same day. Until then `waivers` still valued a pickup over week
18 in a league whose playoffs were over, with a bid. A league's targets now go by the rule its
values go by:

- A league that is no dynasty league says when its playoffs ended and that nothing is left to
  count, in the words its Values tab uses, with no target and no bid.
- A dynasty league lists stashes (`waivers/stashes.py`): the free agent worth most after this
  season for the player worth least then, once the open roster spots are used, down to the 17
  points a stash needed during the season (60 since 2026-12-27, as "Player values" records). They
  are the later values that `values` shows. Each move is counted with the moves above it made, as
  during the season. Pairing the free agents with the players on the roster and the open spots
  another way can list more moves of 17 points or more each, but they add less than 17 points
  over the moves listed for each move more. A free agent with no NFL team is not suggested, as
  during the season, because Sleeper does not say who has retired. A player with no later value
  is not dropped, as in a trade between seasons.
- No bid is suggested, since a bid goes by the points a move adds this season. The note says
  that a bid goes by the points a move adds in a season's weeks, and that none is counted
  between seasons. It first said that Sleeper resets the budget each season, which Sleeper's
  help page says it does not do on its own.
- The notes on what a pickup adds this season are left out once no league shown is still
  played.
- After week 18 the command and the tab say that the regular season is over, as before.

That stash list was then withdrawn, because it suggested moves that Sleeper does not keep
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)). Sleeper's help page "Waivers
for the offseason" says that a league's offseason starts once its championship ends, that a
move made after the championship and before the league is moved on to the next season does not
carry over, and that once the next season's rookie or supplemental draft is scheduled, moves
before it need "Allow Moves Pre-Draft" turned on.

On 2026-12-24 the owner was first asked whether the week-18 list should show a longer set of
stash moves when it adds more in all, even where each extra move adds less than 17 points. The
owner answered "waivers close before the season ends, this question needs to be reevaluated".
The question was asked again with that help page, and with the note that #241 lists up to five
stashes after a dynasty league's last playoff week, so it suggests moves that can't be made or
won't last:

- **A. Follow Sleeper's rules.** Once the championship is over, waivers say moves are closed
  until the next season's league opens them. Once the renewed league allows moves (before the
  draft if it allows that, otherwise after it), waivers list stashes there, counting only later
  seasons until week 1.
- **B. Keep the list as now,** as a plan for when moves open again.

The owner answered A. The first question was not answered, and the question asked again took
its place. The stashes keep the rule they had, that each move has to add at least 17 points
with the moves above it made; the owner was not asked about that again. What was built:

- Once a league's championship is over, `waivers` and the Waivers tab suggest no move in it,
  whatever kind of league it is. They say that Sleeper does not carry a move made before the
  league is renewed into the next season, and that moves open again in the next season's
  league. Between seasons the command says so of each league of the season just played that
  it shows: with a dynasty league, every one but a renewed dynasty league until the next
  season has a week 1, and from then on only each dynasty league not renewed yet. The tab of
  a dynasty league not renewed yet says so too.
- A dynasty league renewed for the next season lists up to five stashes, counting the seasons
  from the next one on, as its values do then, until that season has a week 1. The Waivers tab
  then has no week to pick. No bid is suggested, because a bid goes by the points a move adds in
  a season's weeks.
- Sleeper's help page "Can I set a lineup after our championship has ended?" says that a
  league can be renewed as soon as its championship is over. So once a dynasty league's
  championship is over, `waivers` and the Waivers tab look for the league it was renewed as in
  the NFL's last weeks too, and show that league in its place, with no week. The tab answers at
  the address of either league, and the HTML page shows the renewed league's moves under the
  lineup of the league it was renewed from, after a line that names it. `values` and `trade`
  still read the league of the season being played until its regular season is over.
- Sleeper's API does not say which setting is "Allow Moves Pre-Draft". Neither of the settings
  `offseason_adds` and `disable_adds` is documented, and in the 14 leagues of the owner's kept
  in the local cache, from 2021 to 2026, both are 0. In the owner's dynasty league no free-agent
  add or waiver claim went through from its renewal to the last pick of its rookie draft in
  2024, 2025 and 2026, while drops and trades did, and the first add came within two minutes of
  that pick. So a renewed dynasty league whose draft of the new season is not over, and whose
  `offseason_adds` is 0, gets no move and the line that adds open after the draft, as long as
  the new season has not begun. With any other value the moves are listed, with a line that
  they may have to wait for the draft. A league with no draft of the new season listed is not
  held back either, and its moves get a line that they may not be open yet: the help page
  says that between seasons "only Custom Daily Waivers apply", and the API does not document
  those settings.

Claude chose these details: keeping the stashes' rule of 17 points a move, which the first
question asked about; reading Sleeper's league status "complete" as a championship that
is over, which values and trades did not do until 2026-12-25 (below); saying it of every kind
of league; looking for a
renewed league in the NFL's last weeks for waivers only, once a championship is counted as
over; taking `offseason_adds` 0 as closed and any other value as unknown, on one league's
history; listing the moves of a renewed league with no draft of the new season listed, with
the line that they may not be open yet, where nothing shows whether it takes adds; and giving
`waivers --html` between seasons the answer `start-sit --html` gets, since that page has the
start/sit calls.

The check before the renewed league's draft first ran in dynasty leagues only. A keeper league
renewed for the next season, which is shown from week 1 once that season's schedule is out, got
ordinary pickups before its draft, with no line on the draft
([#292](https://github.com/JustinGOrefice/SportsTools/issues/292)). Now `waivers` and the
Waivers tab make the check in any renewed league where the team has players, so a keeper
league gets the same three answers as a dynasty league: no move and the line that adds open
after the draft where its `offseason_adds` is 0, the moves with the line that they may have to
wait for the draft with any other value, and the moves with the line that they may not be open
yet where no draft of the new season is listed. Once its draft is over it lists its pickups
from week 1, not stashes, since only a dynasty league counts later seasons. A team with no
players gets no pickup in any league, and is told so with no line on the draft; until then a
dynasty team with no players before its draft, in a league whose `offseason_adds` is 0, got
the line that adds open after the draft in its place. The question the owner answered on
2026-12-24 was asked about dynasty leagues. Applying the answer to keeper leagues is Claude's
reading, which rests on Sleeper's help page "Waivers for the offseason" naming the two
together ("making it easy for keeper and dynasty leagues to stay active during the
offseason"). Its line on moves before the draft speaks of a "rookie/supplemental draft", and
does not say whether the same holds before a keeper league's draft. Claude also chose to read
`offseason_adds` 0 the same way in a keeper league, though it was seen only in a dynasty
league; to tell the leagues the check is made in by whether the team has players, not by league
type, so that it reads Sleeper's setting the same way in each and its lines name no type; and to
tell a dynasty team with no players that it has none, as any other team with none is told. Not
checked against a real league: whether a renewed keeper league lists last season's rosters
before its draft. If it lists them empty, the team is told it has no players, as before.

The check also took a draft with no date set as closing adds, though Sleeper's help page
ties its pre-draft setting to a scheduled draft
([#293](https://github.com/JustinGOrefice/SportsTools/issues/293)). On 2026-12-25 Claude read
Sleeper's help pages and docs.sleeper.com for what "scheduled" means there, and for whether
a league's moves are open before its draft has a date. "Waivers for the offseason" says
"During the offseason, only Custom Daily Waivers apply." and "If your rookie/supplemental
draft has already been scheduled for the upcoming season, you'll also need to enable Allow
Moves Pre-Draft in order for teams to continue making transactions." Three pages speak of a
scheduled draft as one with a date and time set: "How do I change the draft date/time?" is
about "the date and time of your scheduled draft", "How do I set a keeper deadline date?"
says "You will need to set your draft date and time first", and "Can I set pre-draft
rankings?" asks for "a pending draft with a draft order setup and date/time scheduled". "Can I
trade during a draft?" says "Once any draft begins, all rosters become locked. This means that
you're not able to add or drop any players." No page says in so many words that adds are
offered before a draft has a date: the pre-draft setting is needed once the draft is
scheduled, "in order for teams to continue making transactions". docs.sleeper.com shows
`start_time` only with an example value, 1515700800000, in each of its draft calls, and does
not say what it holds before a date is set or whether it can be null. Claude took the help
pages to settle the rule: until a draft has a date, only the league's daily waiver settings
apply. That follows the owner's answer A of 2026-12-24 above, that stashes are listed once the
renewed league allows moves. Now:

- While a draft of the new season is under way, as Sleeper lists it, `waivers` and the Waivers
  tab suggest no move in a renewed league, whatever its `offseason_adds`, and say that adds open
  after the draft. Before #293 a league whose `offseason_adds` was not 0 got its moves, with the
  line that they may have to wait for the draft.
- Before a draft that has a date, a league whose `offseason_adds` is 0 gets no move, and one
  with any other value gets its moves with the line that they may have to wait, as before.
- Before a draft with no date, every league gets its moves, stashes in a dynasty league
  between seasons and pickups otherwise, with a line that the draft has no date set yet, that
  until it has one Sleeper's help pages say only the league's daily waiver settings apply,
  which its API does not document, and that the moves may not be open yet.

A draft's date is read from its `start_time`. What Sleeper sends for a draft with no date has
not been seen: if it sends a start time all the same, the draft is read as having a date, as
every draft was read before. A draft that is not complete and is not listed as `drafting` is
read by its start time, whatever its status. That includes a draft that has begun and been
paused, if Sleeper lists it otherwise: "How do I set a keeper deadline date?" says that "the
commissioner can begin the draft at any time, and then pause it immediately", and
docs.sleeper.com does not say what status a paused draft has. With more than one draft of the
new season not over, one under way or one with a date is enough. A league with no league before
it, such as a new league in its first season, is not checked, as before #293, even during its
draft. The checks the issue's second step lists need the owner's machine or account, and were
not made: a drafts answer in the kept cache stored before a date was set, and at the next
renewal the renewed league's drafts answer and transactions before a date is set, and whether
the Sleeper app offers an add then. Whether the owner's dynasty league's drafts had a date for
the whole of each time it took no add is not recorded, so its history does not show whether adds
were open before a date. Claude chose these details: taking the help pages to settle the rule;
reading `start_time` as the draft's date, with a start time of 0 read as none; reading Sleeper's
status `drafting`, which docs.sleeper.com lists only among a league's statuses, as a draft under
way; suggesting no move while a draft is under way in every renewed league, whatever its
`offseason_adds`, which the issue did not ask for, from the help page on trading during a draft;
taking one draft under way, or one with a date, as enough when more than one draft of the new
season is not over; and the wording of the new line.

On 2026-12-24 the owner said that "week 18 generally never counts". The same day Claude told the
owner, without asking, of two places where it still did, and that both would be fixed: a league
without playoffs counted week 18 as one of its weeks, and the reviews graded week 18 and any
week after a league's last. Both were fixed on 2026-12-25
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)). How they were fixed was
Claude's choice:

- A league's last week is the last week of its playoffs, from its settings, or week 17 where they
  do not say, as in a league without playoffs, which Sleeper gives 0 or nothing as the week its
  playoffs start (`last_week` in `lineup/playoffs.py`). The same rule covers a league whose
  settings give the week its playoffs start but not how many teams play in them, which Claude
  added to the fix: its last week is not known, and week 17 is taken as it. Week 17 was already
  the last week the waiver targets counted to there. From the week after it, the start/sit
  calls, the alerts, the matchups and the digest say that the league's season is over, the
  matchups once the week's games have kicked off too, its values and trades count
  only later seasons in a dynasty league and nothing in any other, and `waivers` says moves are
  closed until the renewed league opens them. Until then such a league's week 18 was counted as
  a week still to play: values, waiver targets and bids, start/sit calls, alerts and the chance
  to win its matchup.
- The reviews grade each league on its own weeks up to its last: the lineups, the draft, the
  trades and the waiver moves. They read no matchup or transaction Sleeper lists under a later
  week, so a claim Sleeper lists after the last week is not among the league's claims. Until
  then they graded every finished NFL week, week 18 and the weeks after a league's playoffs
  among them, in a league whose playoffs end in week 16 or earlier too. A claim settled after
  a league's last game and listed under its last week still counted until a later fix the
  same day, below. A review is headed with the weeks that count in at least one league, and
  in the draft, trade and waiver reviews a league whose last week comes before the review's
  last says from when nothing is graded in it. `review --week` and the Review page say why a
  week after a league's last has nothing to review, and the page lists a league's weeks only
  up to its last.
- Left as they were: a dynasty league's values after its last week, which go on counting the
  NFL's games to week 17, as the owner chose on 2026-12-24 ("Decisions"); the NFL's weeks that
  the backtests and the week-1 history read; a league whose settings put its final in week 18,
  which counts that week as its settings say; and the week pickers of the weekly pages, which
  list every NFL week with games still to come, on one league's page too, a week after the
  league's last saying that its season is over, so that nothing is counted in it.

A league Sleeper lists as complete before its last week, such as one that cuts a team each week
and is down to its winner, was over only in `waivers` until 2026-12-25, and the other commands
and the reviews counted its weeks up to its last. From that day it is over in every command
([#291](https://github.com/JustinGOrefice/SportsTools/issues/291)). Each choice here was
Claude's but the one the owner made for a dynasty league:

- The start/sit calls, the alerts, the matchups and the digest skip such a league in the words
  `waivers` uses, "This league's season is over: Sleeper lists it as complete.", on the command
  line, on the HTML pages and in the web app, a week picked on a league's page too, and the
  alerts watch sends nothing for it (`why_over` in `lineup/alerts.py`). After a league's last
  week the words its settings give come first, so a league whose playoffs are over still says
  in which week they ended.
- `values` and `trade` count nothing in such a league unless it is a dynasty league, which
  counts only the seasons to come, with a player's points a game from his games before the
  week. The owner chose on 2026-12-24 to keep a dynasty league's values after its last week as
  they were ("B", "Decisions"). Using that choice for a league listed as complete early is
  Claude's reading.
- The reviews read the week such a league ended from its matchups, since every league of a
  finished season is listed as complete (`ended_in` and `review_last` in `review/season.py`).
  Only a league Sleeper lists as complete is read so, so every other league's reviews read and
  grade what they did before. The issue suggested taking, for each team, the last week before
  Sleeper shows it without players, and the latest of those. That gives a week too early where
  the runner-up is never shown without players, as in one of the leagues below, and reads a
  league in which one roster is emptied as over, so Claude chose another rule. A team is out
  from the first week Sleeper shows it without players after a week with them. The league ended
  in the week before the first week in which one team or none is left that is not out, or in
  which a team that is out has players again while fewer teams are left than are out. A team
  that has players again while at least as many teams are left as are out is back in, and a
  week with no sides is passed over. Where the matchups show neither, the last week its
  settings give stands. The draft, trade and waiver reviews say from which week nothing is
  graded, and `review --week` and the Review page say why a later week has nothing to
  review.
- What Sleeper shows once such a league is over was checked on 2026-12-25 through the tool's
  own client, on the documented matchups and rosters calls, in two leagues that cut a team
  each week, one of 2025 and one of 2026, both over after week 15. Only what the
  fields hold was looked at; no name, id or score is kept. A team's `players` is empty from the
  week after it is cut, and in week 15 two teams have players. In the 2025 league weeks 16 to
  18 show players again for nearly every team, the runner-up among them, so the runner-up has
  players in every week. In the 2026 league week 16 shows players again for nine of the teams
  that were cut and none for the runner-up, and weeks 17 and 18 for the winner alone. Every
  side has a `matchup_id`. The rosters call now lists players for the winner alone in both.
  Their settings give 0 as the week the playoffs start, a `type` of 3 and a `last_chopped_leg`
  of 15. Sleeper's documentation describes neither, and the end rule above reads neither. From
  2026-12-25 the tool reads both to tell such a league and count its weeks (#290, below).

A guillotine league cuts the team with the lowest score each week until one team is left. Until
2026-12-25 the tool counted one as any league without playoffs: its weeks to week 17, the bid held
to half of the budget left until then, and a cut team told only that it had no players
([#290](https://github.com/JustinGOrefice/SportsTools/issues/290)). The owner's answers there,
on 2026-12-25, were "A, model it": "Count only the weeks the league has left and lift the bid
cap in its last week. Weight a pickup's or a player's later weeks by the chance the team is
still in the league then. Give the chance to survive this week and to be the last team left, in
place of the matchup and playoff odds." To tell one: "read `settings.type` 3, and
`last_chopped_leg` for the weeks cut so far, the way `settings.type` 2 is read to tell a dynasty
league. Both are fields of the documented league call." And: "How each part is built is Claude's
choice. That includes counting the weeks left from the teams that still have players, which
assumes one team is cut each week." Claude split the work into five parts, each of which works
on its own: the weeks left, the bid cap and the cut team; the chance to survive the week's cut;
the chance to be the last team left; the weighting of later weeks by the chance the team is
still in, for trades as well as pickups and players; and best-ball guillotine leagues. The
first part is described here, from 2026-12-25. Each choice in it is Claude's:

- A league is one that cuts a team each week when its settings give type 3 (`League.is_guillotine`
  in `sleeper/models.py`). While it is in play, from the end of its draft until Sleeper lists it
  as complete, a team is in it while it has a player on any of its lists, the reserve and taxi
  lists included, and a team with none has been cut (`in_league` and `is_cut` in
  `lineup/guillotine.py`). The rosters are not counted before the draft, when no team has
  players, nor once the league is complete, after which Sleeper's matchups were seen to show
  the cut teams' players again (above).
- One team is taken to be cut each week, as the owner's answer names. The teams left say how
  many have been cut. The next cut is in the later of the week after `last_chopped_leg` and
  the league's first week plus the teams cut so far, so a league read in the days after a cut,
  before Sleeper's week moves on, or from a league list cached before the cut, is read right,
  and so is a first cut after the league's first week. The last two teams play in the week of
  the next cut plus the teams left, less two, and that is the league's last week (`cuts`, and
  `last_week` in `lineup/playoffs.py`). After a week with two cuts the count runs a week long.
- Before any team has been cut, with every team still in and no `last_chopped_leg`, a week
  whose games are over is taken to have had no cut, as in a league whose first cut comes after
  its first week, so the next cut is no earlier than the latest week up to the one looked at
  whose week before is over (`earliest_cut`). This came with the third part, on 2026-12-25, so
  that the weekly commands count the weeks `matchups` and `playoffs` do: until then four teams
  from week 13 with none cut in week 15 had their last week in week 15, so `values` and
  `waivers` stopped there and the season read as over in week 16 while `playoffs` had the four
  play to week 17. A week looked at ahead of weeks still to play moves nothing, and a roster
  Sleeper has emptied, as against a league list read before the first cut, counts as a cut
  made, so the rule is not used then. It was Claude's choice.
  Where the rosters are not counted, as in the reviews, the last week is the league's first
  week plus its teams, less two, or `last_chopped_leg` where that is later.
- Week 17 is the latest, since the owner said on 2026-12-24 that "week 18 generally never
  counts" (above): where at one cut a week the last two teams would play after it, the season
  ends with week 17, and the lineup commands say so after it.
- The season is over once the open week, the later of Sleeper's week and the week of the next
  cut, is after the last week (`open_week`, and `why_over` in `lineup/alerts.py`). So once the
  last two teams' cut leaves one team, the season reads as over before Sleeper's week moves
  on: "This league's season is over: it cuts a team each week, and its last two teams played in
  week 15."
- The rosters of such a league are read in every weekly command that needs them, from the
  call the commands already make, cached for five minutes. No other league reads anything new.
- A team that has been cut is told "Your team has been cut: this league cuts the lowest score
  each week, and Sleeper shows your team without players." in `start-sit`, `alerts`,
  `matchups`, `playoffs`, `waivers`, `values` and `trade`, on the HTML pages and in the web
  app, whose trade page refuses it with the same words. Other leagues keep the words for a
  team with no players. The digest needed no new rule: start/sit's reason is its line for the
  league, and a digest with no other lineup that decides anything is not sent.
- In the week the last two teams play the bid's cap of half is lifted, as in a league's last
  week of playoffs, and the bid's sentence names the week. Where week 17 ends the season
  early, week 17's bid gives the sentence any league's last week does.
- `values` sets the replacement level for a lineup for each team left, and says "with the 3
  teams left". The waiver targets, values and trades counted every week to the last in full,
  as for any league, until the fourth part, below, weighted them by the chance the team is
  still in.
- Until the second part, below, `matchups` gave no chance to win a game against one team in
  such a league and said so: "This league cuts the lowest score each week, so a chance to win
  a game against one team is left out." `exposure` counted its starters as before the first
  part, against the team Sleeper lists against yours. Until the third part, below, `playoffs`
  said that the league has no playoffs and in which week its last two teams play, as it still
  does before the draft and once the season is over. `lineup` and the web app show no record
  for such a league.
- Claude checked the rule on 2026-12-25 against two such leagues read through the tool's cache,
  one of 2025 and one of 2026, both starting in week 1 and both complete, counting only,
  with no name, id or score kept. In each, one more team was shown without players each week
  from week 2 to week 15, which leaves two in week 15, and in every one of those weeks it was
  the team with the lowest score of the teams left the week before. The 2026 league showed the
  same in week 16, which emptied the runner-up, and had 15 transactions of the type `chopped`,
  each with a `leg`; no such transaction of the 2025 league was cached. Every side of every
  week has a `matchup_id`. The settings keys that name a chop or a leg are `last_chopped_leg`,
  `last_scored_leg` and `leg`, each a whole number. So it shows one cut a week, as the rule
  takes it, and the last week it gives for both is week 15, as their `last_chopped_leg` says.

The second part, the chance to survive the week's cut, followed on 2026-12-25 and was tested
with made-up leagues only. Each choice in it is Claude's:

- In such a league `matchups` gives the chance that your score is not the lowest of the teams
  left this week, in place of the chance to win, with the lineup as set and with the start/sit
  changes (`lineup/survival.py`). Each team's score is normal, as for the chance to win, and
  with `SAME_GAME_LINK` at 0 the teams' scores are independent of each other, so the chance
  that one team has the lowest score is one integral over its score: the chance of each score
  times the chance that every other team scores more. Simpson's rule works it out over nine
  spreads either side, in 16 panels, each halved, at most 40 times, until its halves agree
  closely enough to keep the whole within about 1e-10, so that the steep step of a team whose
  spread is near zero is followed closely. In a made-up league of 18 teams the chances took
  under a tenth of a second and summed to 1 within 1e-10, and each was within 2.1 standard
  errors of a simulation of 200,000 runs from a fixed seed. Over 2,000 made-up pairs of
  teams, with spreads from 0.01 to 40, the chance matched the chance to win to within 1e-9.
  Were the link set above 0, the links between teams would be left out, as each team's own
  would not.
- Every other team left counts as its lineup is set now, with the points so far, as the
  chance to make the playoffs counts the other teams. A team whose every starter's game is
  over has a fixed score. A tie for the lowest score between fixed scores, compared to the
  hundredth as Sleeper scores, is split evenly, since Sleeper does not document how it breaks
  one. A chance is kept off 0 and 1 unless the fixed scores settle it: every score fixed, or
  yours fixed and another fixed score lower.
- The report lists every team left with its projected score as set and its chance to have the
  lowest score, the likeliest first, then your starters, and no other team's. Its cautions
  count the other teams with a slot that will not score as it stands, a starter without a
  projection or one in a game on now, and name your own such starters.
- The riskier or steadier choice checks each bench player against the chance to survive, as
  the chance to win checks them (`bench_swaps` in `lineup/matchup.py`). The line before the
  swaps says which helps by the first one listed, where the chance to win says it by who is
  expected to win: a score that can swing high when that swap starts the player whose
  projection misses by more, and a steadier score otherwise.
- When Sleeper still pairs your team with another, the report names that team and says the
  game is left out.
- The chance is for the week of the next cut. A later week says the teams left then are not
  known yet while the week before it still has games to play. Once a team has been cut, it
  says so too while the next cut's games are over and Sleeper has yet to make it, since one
  team is taken to be cut each week: "Week 15's games are over, and Sleeper has yet to make
  its cut, so the teams left in week 16 are not known yet." Before any team has been cut, once
  the week before is over, as in a league whose first cut comes after its first week, the
  teams with players are the teams left, and the chance is given. A week before the next cut
  whose games are over, with your team still in, says that Sleeper has made its cut and names
  the next, in place of saying that every game of it has kicked off. One still to play, as the
  count can give after a week with two cuts, gets the chance, since the teams left play it. A
  week before the league's first says that no team is cut before it.
- Until the fifth part, below, a best-ball league that cuts the lowest score each week got no
  chance to survive, and the report said so, since Sleeper sets its lineups.
- `exposure` lists only your starters in such a league, since no one team is your opponent,
  each weighed by how far the chance to survive moves when he scores one spread below and one
  above his points, and its notes say what the two chances are there. The digest gives the
  chance's first line, and the web app's Matchup tab shows the report's lines and table.

The third part, the chance to be the last team left, followed on 2026-12-25 and was tested
with made-up leagues only. Each choice in it is Claude's:

- In such a league `playoffs` gives the chance to be the last team left in place of the chance
  to win the title, with each team left's points so far, from Sleeper's standings, and its
  chance to survive the next cut, the likeliest to be the last first (`survival_odds` in
  `lineup/survival.py`, and `_last_team` in `weekly.py`).
- The chance to survive the next cut is the exact one of the second part. In the week it is
  now it is the one `matchups` gives with your lineup as set; a test checks that the two are
  the same number.
- The weeks after it are played out 20,000 times from the fixed seed the chance to make the
  playoffs uses. Each team's score in a week is normal around its points with its spread, and
  independent of every other team's, and the lowest is cut. A tie between fixed scores,
  compared to the hundredth, is broken at random by the same seeded draws, as Sleeper
  documents no tiebreak. A run stops once one team is left.
- A team's chance to play a later week, and to be the last team left, is its exact chance to
  survive the first week's cut times the share of the runs in which it survives that cut that
  keep it in until then. So the playoffs agree with the matchup, the week after the first is
  exact, and with two teams left so is the chance to be the last. The chances to be the last
  team left then add up to 1 only to within the simulation's error. A team that no run keeps
  past the first week gets the least a chance can be. Every other chance is kept off 0 and
  1, as the chance to make the playoffs is, unless the team is sure to be cut in the first
  week.
- A later week counts every team, yours included, with the lineup the start/sit engine would
  set from its roster as it is now, with today's injury statuses, Out and Doubtful for the next
  week to be played only, as the playoffs count a later week. The players a cut team leaves on
  waivers count for no team.
- The first week is Sleeper's week while its games are still to play, as the chance to survive
  in `matchups` takes it, so after a week with two cuts it is the week the teams left play,
  not the count's next cut. Once its games are over and the count has its cut made, before
  Sleeper's week moves on, it is the week after, and before the league's first week it is
  that week. In both the report says why, and that each team counts in that week with the
  lineup the start/sit engine would set, since a week after Sleeper's is counted that way
  whatever lineup is set in it. Where Sleeper's week comes after the count's next cut and
  `matchups` gives no chance for it, since Sleeper has yet to make that cut, `playoffs` gives
  no chances either and says the teams left are not known yet: one of the teams with players
  will not play Sleeper's week, and counting it would put the last two a week late.
- The last two teams play in the first week plus the teams left, less two, which is how the
  runs play it. That is the first part's last week except after a week with two cuts, where
  the first part's count runs a week long and the runs start from the week the teams left
  play now.
- Where at one cut a week the teams left would play after week 17, the chance to be the last
  team left is left out and the report says why. The chance to survive the next cut is still
  given, and the weeks to week 17 are still played out, since the fourth part weights the
  weeks by them.
- A team Sleeper has cut is told so and still sees the table of the teams left. Once one team
  is left, the report says it has won the league, before the season reads as over: "Your team
  is the last one left: it has won the league." During the draft, once Sleeper lists the
  league as complete and once its season is over, `playoffs` says when the last two teams
  play, as in the first part. While your team has no players yet, as before the draft, it
  says the team has none, as in any league. A best-ball guillotine league was skipped, as any
  other best-ball league still is in `playoffs`, until the fifth part, below.
- The report's notes say how the chance is worked out, and leave out how the chance at the
  title is when no league in the report gives one. The digest adds the chance to be the last
  team left, or that your team has won, but not for a team Sleeper has cut, whose line says
  so already, nor where the chance is left out, since the matchup gives the next cut's.
- The web app's Playoffs tab gets the chance through the playoffs page's existing table of the
  chance to make the playoffs, its cautions after its headline, and the line that your team
  has won in place of a chance, so it needed no new code.
- In a made-up league of 18 teams in week 1, the most weeks and teams a league that ends by
  week 17 can have, `playoffs` took 1.7 seconds on 2026-12-25, of which the 20,000 runs were
  about 1.4. A made-up league of 32 teams, which plays out to week 17, took 3 seconds.

The fourth part, each later week at the chance the team is still in, followed on 2026-12-25
and was tested with made-up leagues only. Each choice in it is Claude's:

- In such a league the waiver targets, the values and a trade count the week of the next cut
  in full, since every team left plays it, and each week after it at the team's chance to
  still be in then, from the runs of the third part (`week_weights` in `lineup/survival.py`,
  `_still_in` and `_weights` in `weekly.py`). A test checks that each command's weights are
  the playoffs page's chances. The engines take the weights as a map from week to weight, in
  which a week left out counts in full, not as a field of each week's outlooks, which are
  rebuilt in places that would drop it.
- A week's gain and cover count times its weight, and their variance times its square, and
  the chance that a move or a trade adds points comes from the same counted figures
  (`counted_gain`, `counted_cover` and `counted_variance` on `WeekGain` and `TradeWeek`). The
  bounds that let the waiver targets skip a move count each week times its weight, so they
  still hold, and a test checks that the moves found are the same without them. The lineup
  points a bid is set against count at the weights too, so a chance shared by every week
  scales the gain and the cover and leaves the chance and the bid as they are. The checks
  that a move adds nothing in a week stay unweighted, since a weight shared by a week's
  figures changes no comparison within it. So does the chance that a pickup who would only
  sit adds points, from each week's chance that a starter misses, as a shared weight leaves
  any other move's chance as it is, except that a week counting nothing, as one no team left
  plays, is left out of it: nobody who misses that week costs the team anything. A drop among
  players who cost nothing goes by their points at the weights.
- `waivers` and `values` count your team's chances, for every player, other teams' and free
  agents included, so a value is what a player is worth to your team, and the replacement
  level comes from the weighted points. A trade counts each team at its own chance: its
  lineups, the player it drops and the pickup for a spot it frees. A trade's values count
  your chances, as `values` does, and its notes say a value is what a player is worth to
  your team, not to any team in the league, as they say elsewhere. A trade's or a pickup's
  own effect on a team's chance to survive is not counted.
- Each week's reason in the waiver targets and in a trade gives what the week counts for,
  where that reads differently to a tenth of a point: "At the 7% chance your team is still
  in then, it counts +0.0.", so the reasons still add up to the total. A line on cover for
  injuries adds "Each week counts at the chance your team is still in then." The waiver
  targets end with "This league cuts the lowest score each week, so each week after week 15
  counts at the chance your team is still in then: 81% in week 16 and 63% in week 17.",
  naming up to three weeks and giving a range past that, or one chance where every week's
  reads alike. A chance that is settled reads 0% or 100%, as on the playoffs page, so a week
  no team left plays reads "0% in week 17", not "<1%", which says a chance is left. It goes
  through the note a keeper or dynasty league has, so the HTML page and the web app show it,
  and no move shows none. `values` adds it to its lead, with "Every player counts at your
  team's chance, so a value is what he is worth to you.", and a trade gives both teams'
  chances after who changes hands.
- Every week counts in full in the week the last two teams play, since no week after the
  next cut's is left, once the season is over, and while Sleeper has yet to make a cut whose
  week is over, when `playoffs` says the teams left are not known. So did every week of a
  best-ball league, which `playoffs` gave no chances for, until the fifth part. A week of the
  first part's horizon after the week the runs have the last two play, as after a week with
  two cuts, where the first part's count runs a week long, counts nothing. Since
  [#574](https://github.com/JustinGOrefice/SportsTools/issues/574), 2027-01-02, every week
  counts in full too when Sleeper does not give the week's matchups, which the chances rest on,
  where the error ended the three commands before. Their reports say so in place of the
  chances, the waiver targets also where they have no move (`unread_week`), and `playoffs`
  still ends with the error.
- `waivers` projects every team's players in its own run of each week, and the runs of the
  chances reuse its outlooks and those of `values` and `trade`, so the projections run once a
  week. A player they leave out, such as a starter Sleeper lists for this week who is on no
  roster now, is projected on his own. A test counts the runs. In a made-up league of 18
  teams in week 1 with 60 free agents, `waivers` took about 4.3 seconds on 2026-12-25,
  against 3.2 with the chances left out.

The fifth part, best-ball guillotine leagues, followed on 2026-12-25 and was tested with
made-up leagues only. Each choice in it is Claude's:

- In a best-ball league that cuts the lowest score each week nobody sets a lineup: Sleeper
  starts each team's highest-scoring lineup once the week is over, as for a best-ball game
  (above). So `matchups` gives the chance that your best lineup of the week does not score
  the least of the teams left, every team left scoring its best lineup of the week, from each
  team's players who can score, from its roster as it is now, with Sleeper's points so far
  (`best_ball_survival` in `lineup/best_ball.py`, `_best_ball_survival` and
  `_LeagueWeeks.best_lineups` in `weekly.py`). There are no start/sit changes and no riskier
  or steadier choice, and the report says Sleeper sets the lineup itself.
- A best lineup's score is not normal, and the lowest of several is no one integral, so the
  chance is not exact: each of 5,000 runs, from the fixed seed the best-ball game uses, draws
  every team's players, the teams in the order of their roster ids, and each team scores its
  best lineup of the draws. One set of draws gives every team's chance to have the lowest
  score, and the mean and spread of every team's best scores, so every chance comes from the
  same runs. With two teams left the draws are the best-ball game's, and a test checks that
  the chance to survive is the chance to win from them. A tie for the lowest score is split
  evenly, since Sleeper documents no tiebreak (`lowest_share`). Each chance is kept off 0
  and 1, as the best-ball game's is, unless the games already over settle it, as the second
  part settles the chance in any guillotine league: a team whose every player's game is over
  is sure not to be cut while another such team scored less, and once every game is over
  every chance is settled. The first version kept every chance off 0 and 1, so in the hours
  between the next cut's last game and Sleeper making the cut, `playoffs` gave a team sure to
  be cut <1% to survive, where a league without best ball gives 0%. Claude's choice.
- The report lists every team left with the mean and spread of its best lineup's score and
  its chance to have the lowest score, the likeliest first, then every player of yours who
  can score, as for a best-ball game. Its cautions count the players of the other teams
  without a projection or in a game on now, not their slots, since a best lineup fills a slot
  any player on the roster can, and end with how a best lineup and the chance are worked out.
  The web app's Matchup tab shows these lines and the table with no new code.
- Where the players who fit each two of a team's starting slots are apart or one group holds
  the other, as in any league whose slots' positions are nested or apart, as those of a
  position's own slot, FLEX, SUPER_FLEX, the defenders' slots and IDP_FLEX are, the best
  lineup of a draw is found by filling the slots from the fewest players who fit them to the
  most, each with the highest score left that fits it, a slot left empty where that score
  would take points off, as the start/sit engine leaves one (`fill_order` and
  `filled_score`). That is exact there: whenever two slots share a player, every player who
  fits the earlier one fits the later one too, so the earlier slot loses nothing by taking
  its best fit first. The rule is checked on each team's players rather than on the slots'
  positions, so it holds for a player listed at more than one position too: with slots RB and
  WR, one player who fits both and one who fits RB alone, WR goes first. The first version
  checked the slots' positions alone, which a player at two positions would break, though
  each player fits the slots of his one position today. Tests check the filling against the
  start/sit engine's assignment over 400 seeded draws for each of three sets of slots, scores
  below zero and a punter included, and over 300 made-up leagues and teams drawn from every
  kind of slot and position, with players at up to three positions. Where two slots' players
  overlap without either group holding the other, as WRRB_FLEX's and REC_FLEX's do for a
  team with a receiver, a back and a tight end, the assignment is used. All of this is
  Claude's choice. In a made-up league of 18 teams with 16 players each and nine starting
  slots, the assignment took `matchups` about 10.5 seconds and the filling about 1.1.
- `playoffs` gives the chance to be the last team left in such a league. The week of the next
  cut counts each team's best lineup of the week, as `matchups` counts it, so the chance to
  survive the next cut is the one `matchups` gives, and the runs draw each team's score that
  week around the mean of its best lineup's, with its spread. A test checks that the two are
  the same number. So the playoffs agree with the matchup, as the second and third parts tie
  them, and the week after the next cut, whose chance to be still in is that chance, gives
  the fourth part's weights the same figure. Counting that week with the lineup Sleeper shows
  as set would count starters that nobody chooses and that do not score as the week's lineup.
- Each later week counts every team with the lineup the start/sit engine would set, as in
  any guillotine league. A best lineup in each later week would need its own set of draws for
  every team, about 0.9 seconds a week in the league above, so about 14 seconds more in week
  1, with 16 weeks after the first. The report says so where the chance to be the last team
  left turns on a later week's cut, so not with two teams left, nor where that chance is left
  out because the last two would play after week 17: "Later weeks count each team with the
  lineup the start/sit engine would set, not its best lineup of the week, which undercounts
  every team, and most of all a team with a deep bench." The plan's line said "undercounts
  every team alike", but a best lineup gains most over the engine's where bench players may
  outscore the starters, so the engine's lineup undercounts a deep bench by more, which
  also tilts the later chances against such a team. Claude's choice. The report also says
  how the first week is worked out, and leaves out the line that the first week counts the
  lineup the start/sit engine would set after a cut or before the league's first week, since
  in a best-ball league that week counts best lineups too, from the rosters as they are now.
  The notes on how the chance to be the last team left is worked out said the next cut's
  chance is "worked out exactly, as for the matchup", which the best-ball line contradicts,
  so they say it is "the one the matchup gives, worked out exactly outside a best-ball
  league".
- The waiver targets, values and trades weight their later weeks by these chances, as the
  fourth part does, and add the same line on later weeks after their line on the chances
  where a week they count turns on a cut after the next one (`rests_on_later_cuts`). The week
  right after the next cut's counts at the chance to survive that cut alone, from best
  lineups, so with three teams left the line is left out, and a week that counts nothing,
  once the league is over, turns on no cut. The first version added the line wherever a
  later week was counted, and on the playoffs page wherever more than one week was played
  out, the capped league whose page gives only the next cut's chance included. Claude's
  choice.
- `exposure` still leaves out a best-ball league, as it does any best-ball league, since no
  lineup of yours is set. The digest gives the chance to survive and the chance to be the last
  team left after the line that Sleeper sets the lineup itself, and is not sent where no other
  lineup of yours decides anything, as for any best-ball league.
- In a made-up league of 18 teams in week 1 with 16 players each and nine starting slots,
  `matchups` took about 1.1 seconds on 2026-12-25 and `playoffs` about 3.1, against 0.2 and
  2.7 for the same league without best ball, and `waivers` about 3.4 against 2.8. In the third
  part's league of 18 teams with six players each they took 0.5 and 2.1 seconds, against 0.07
  and 1.3.

A claim settled after a league's last game still counted in the waiver review when Sleeper
listed it under the league's last week, among the league's claims and the owner's moves, until
that too was fixed on 2026-12-25
([#296](https://github.com/JustinGOrefice/SportsTools/issues/296)). In a made-up league whose
last week is week 9, the run settled on the Wednesday after week 9's games took the count of
claims from 2 to 4 and their median from $25 to $47.50. How it was fixed was Claude's choice:

- The review leaves out every claim and free-agent move, complete or failed, that went through
  or failed once the last game of the league's last week had kicked off, whatever week Sleeper
  lists it under. Its time is Sleeper's `status_updated`, or `created` without one, and the
  kickoffs are those of nflverse's schedule, which the review already reads (`season_close` in
  `review/waiver_review.py`, `settled_before` in `review/transactions.py`). Nothing a move adds
  once that game has kicked off can play in the league. A move at the kickoff itself is left
  out too, as a week counts for a move only when its first game kicked off after it. The
  league's last week is the one the reviews read, so in a league Sleeper lists as complete
  before its last week it is the week its matchups show it ended in (#291, above).
- Kept as before: a claim or move Sleeper gives no time, every one when the schedule gives no
  time for the last week's games, every move made before the last game, such as a pickup on
  the Sunday of a final that ends on Monday night, and every trade. No week after the league's
  last is read: the read of the week after it, taken out the same day because it counted the
  run settled after the final, is not brought back.
- A move left out is left out of everything the review counts and grades, so a pickup the
  owner dropped after the final counts his weeks on the roster up to the league's last. It is
  still read for who was free, since the rosters Sleeper shows for the last week can show what
  it added: a player it added was free until then, not on another team's IR or taxi squad all
  season.
- A move made once the league's last week was under way has no week left to be graded on. Once
  that week has finished the review says "This league had no week left after it, so there is
  nothing to grade.", and "after any of them" for a team none of whose moves has a week, where
  it said that no week had finished since. The trade review still says that of a trade made
  then.
- This rests on how Sleeper was seen to list claims. Its documentation says only that the
  round of the transactions call is "The week you want to pull from" and that `leg` is, "in
  football, this is the week". Claude's second review of #289 read Sleeper's answers as listing
  a claim under the week it was made in, so the run settled after a league's last game is
  listed partly under its last week and partly under the week after. Applying to the review
  what Sleeper's help page "Waivers for the offseason" says, that a move made after the
  championship does not carry over, is Claude's reading too. The owner chose on 2026-12-24 to
  follow Sleeper's rules for the offseason in `waivers` once a dynasty league's championship is
  over ("Decisions"), which this does not change.

In the trade and waiver reviews a player let go in the days after a week's games lost that
week's points, until that was fixed on 2026-12-25 too
([#308](https://github.com/JustinGOrefice/SportsTools/issues/308)). No week counted for the
team that got a player from the week Sleeper listed the drop or trade that sent him away under,
and Sleeper lists many moves made after a week's games under that week. In the Sleeper answers
kept in the tool's cache on 2026-12-25, of the completed free-agent and waiver moves with a drop
made between two weeks' games, 114 were listed under the week just played and 217 under the
next. The 10 made on the Monday night or the Tuesday were all listed under the week just played,
of the 275 made on the Wednesday 104 were and 171 were listed under the next, and the 46 made on
the Thursday were all listed under the next. In 113 of the 114, that week's matchups still
showed the dropped player on the roster that dropped him. In a made-up league, a player got in
a trade and dropped the day after week 12's games was credited with 10 points in 1 week, not 20
in 2. The waiver review already kept the last week for a pickup dropped after the final,
since #296 left out the moves settled then, but the trade review did not. How it was fixed
was Claude's choice:

- A player stops counting for the team that got him from the first week whose first game
  kicked off after it dropped him or traded him away (`let_go` and `first_week_after` in
  `review/transactions.py`). The move's time is Sleeper's `status_updated`, or `created`
  without one, and the kickoffs are those of nflverse's schedule, as for the week a player
  starts counting. So a player dropped on the Tuesday after a week's games keeps that week
  where Sleeper's matchups show him for it, and one dropped after a league's last game keeps
  its last week in both reviews, whatever week Sleeper lists the move under. A move made
  during a week, once its first game had kicked off, keeps that week for the team too. Week 18,
  which counts in no league, is never read for it.
- The same holds for a trade that sends a player away, for a player taken with a pick that
  changed hands, who counts from the later of the trade and the draft, and in a league that
  cuts a team each week, where nothing counts for a team after it was cut anyway.
- A player the team got back still counts once, where Sleeper gives the moves a time and the
  schedule gives the weeks' games one. The move that got him back counts from the weeks after
  it, and none of those weeks counts for the earlier one.
- Kept as before then: a move Sleeper gives no time was taken as made before every move with
  one (`later`), and a week whose games the schedule gives no time counted after every move
  that got a player, so a week could count twice for a player got back, or for neither move.
  Leaving these was Claude's choice. They were fixed the same day
  ([#312](https://github.com/JustinGOrefice/SportsTools/issues/312)): a move with no time is
  placed just before the first game of the week Sleeper lists it under, a drop with no time
  keeps that week where its matchups still list the player, and no week counts for two of a
  team's stints with a player (`stint`, which replaced `let_go`). The 754 transactions in the
  Sleeper answers kept in the tool's cache on 2026-12-25 all had a time, so this guards
  against a case not yet seen. How it was fixed was Claude's choice.
- The waiver review's cut after the league's last game (#296, above) is kept for everything it
  counts. For when a pickup stops counting it now changes nothing, since no week read kicked off
  after a move it leaves out.
- This rests on how Sleeper was seen to list moves, since its documentation says only that
  `leg` is, "in football, this is the week".

In the waiver review, who was free when a move was made was read from the rosters before the
moves made after a week's games, until that was fixed on 2026-12-26
([#314](https://github.com/JustinGOrefice/SportsTools/issues/314)). The review read them from
the matchups of the week Sleeper listed the move under, taken as the rosters once that week's
moves were made. Those matchups show the rosters the week was played with. In the Sleeper
answers kept in the tool's cache, read on 2026-12-25 with only counts kept, they showed 219 of
229 adds and 266 of 268 drops made before the week's games, 105 of 110 adds and 79 of 98 drops
made during them, and none of 125 adds and 1 of 119 drops made after them. The next week's
matchups showed 122 of those 125 adds and all 119 drops. For 64 of the 130 completed claims and
free-agent moves made after their week's games, another move had been made between those games
and them. Counted in the same kept answers on the same day: 754 transactions, every one with a
time, of four types. They are waiver claims, free-agent moves, trades, and 15 of type `chopped`
in the leagues that cut a team each week. Each of the 15 went through, names one roster, adds
nobody and drops the cut team's whole roster, 13 or 14 players. 14 of them went through about
four hours after their week's last game kicked off, before the first run of claims after it. In
the other, a free-agent move came between the games and the cut. The claims of one run carry
the same time, to the second. How it was fixed was Claude's choice:

- Who was free is read from the league's claims, free-agent moves, trades and cuts that went
  through, whatever week Sleeper lists them under, and from the matchups of each week from the
  first whose first game kicked off after the move (`free_agents_when` and `seen_after` in
  `review/waiver_review.py`). A player those moves named before the move stands where the last
  of them left him: a trade lists the players it moved among its adds and its drops, so they
  stay on a roster, and a player it released is free. For anyone else the first thing seen of
  him after the move decides: a claim or free-agent move that added him found him free, and a
  move that dropped him, a trade or a cut that named him, or a week's matchups listing him,
  found him on a roster. A week's matchups come after the moves made before its last game
  kicked off. This covers the reserve and taxi lists too, by when the moves went through,
  where `stashed_in` went by the week Sleeper listed them under.
- A waiver claim is read as of the rosters going into its run (`same_run` in
  `review/claims.py`, for claims with a time): the run's other claims count as after it,
  whatever week Sleeper lists them under. A player another team won in the run was free, and
  one dropped in it was not. What the same team's other claims of the run added is not set
  against its claim.
- Where Sleeper's matchups of that first week were not read, those of the week the move is
  listed under are read.
- A move with no time is placed as #312 places it. The moves settled after the league's last
  game (#296, above) are still read, but not for the reason given there: a week's own
  matchups almost never show a move made after its games. What such a move dropped still says
  the player was on a roster before it.
- This rests on what Sleeper's matchups and transactions were seen to show, since its
  documentation says neither what a week's matchups show nor that a team's cut is a
  transaction of type `chopped`.

The Settings page's own install button did not show that evening, though Chrome offered the
install from the address bar ([#69](https://github.com/JustinGOrefice/SportsTools/issues/69)).
What held it back that evening was not pinned down. Chrome's rule that held a page's offer
back until the page had been clicked and viewed for 30 seconds, which web.dev still lists,
left Chromium in December 2024, and a fresh profile of Chrome 159 sends the offer within a
second of opening any page of the app. Chrome makes no offer on a device where the app is
installed already, so the page now says so when a browser that makes offers has not, and its
steps name the install entry in Chrome's and Edge's menus. Tried again after midnight, on
2026-12-12, in the same Chrome: the button showed, and installing from it worked.

A command the engine names between backticks, as in the note on a week that is over, showed
its backticks as text in the web app and on the pages that `start-sit --html` and
`waivers --html` write. Since 2026-12-12 both show it as code, without the backticks, and the words
stay the engine's ([#70](https://github.com/JustinGOrefice/SportsTools/issues/70),
[#88](https://github.com/JustinGOrefice/SportsTools/issues/88)). The review's HTML pages,
which followed, show it the same way.

The owner installed it on an Android phone over https on the night of 2026-12-11, following
the [Web App guide's phone-install steps](wiki/Web-App.md#on-a-phone). A certificate
authority whose name constraints named only the computer's address had its key deleted once the service's
certificate was signed, and Windows passed the port on to WSL. Chrome showed the page as not
secure until it was allowed to find nearby devices. The app then installed, opened in a
window of its own, and showed the Leagues, Alerts and Smart bets pages at the phone's width.

The review of the steps found that a constraint binds only the kinds of name it lists: one
on addresses alone leaves every site name open, and Chrome trusted a certificate for
`localhost` from such an authority. `scripts/phone-cert.sh` therefore also allows, of names,
only the reserved `invalid`. With that, Chrome refused the `localhost` certificate and
still trusted the address. The authority on the owner's phone predates that. It can sign
nothing, because its key was shredded, and the next certificate, due by December 2027,
comes from the script.

Still to do: a league's own page on a phone, and an iPhone.

The pre-kickoff alert followed on 2026-12-21
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), sent to the owner's phone
by web push, now that the server runs all the time:

- `sportstools alerts --watch` follows the week Sleeper says it is and nflverse's schedule.
  The kickoffs are grouped in rounds: a game that kicks off within the lead of a round's
  first joins it. 60 minutes before each round (`--lead` changes it), the lineups are read
  afresh and checked as `alerts` checks them. It sends the alerts on starters in that
  round, and every other alert not sent yet that week, so a Sunday-night starter flagged
  on Thursday is named then, and again before his game if he still is. A tap opens the
  Alerts page. A check that cannot read Sleeper or nflverse, or reach any device, is tried
  again 5 minutes later: three times at most at first, and since 2026-12-22, as the owner
  chose, every 5 minutes until its kickoff (below).
- Web push is built in `push/webpush.py` from RFC 8291's encryption and RFC 8292's VAPID
  signature, with the `cryptography` package, which was added. pywebpush was not, because
  it brings nineteen packages, aiohttp and requests among them. The encryption matches
  RFC 8291's own example byte for byte. Notifications go only to the push services of
  Chrome, Firefox, Safari and Edge, over https, so a subscription cannot point the server
  at an address of someone's choosing.
- `sportstools push-key` makes the key, which `.env` keeps as `SPORTSTOOLS_PUSH_KEY`. It
  will not replace one without `--replace`, since every device would then have to turn
  notifications on again.
- The Settings page turns them on and off on each device and sends a test, through three
  POSTs under the login. The devices are kept in the SQLite store, whose schema moved to
  version 3, and a device whose push service says it is gone is dropped, as is one whose
  address or a key, as the store holds it, cannot be used.
- On the server, `alerts-watch` runs it from the same image and volume, held to 384 MB,
  over twice the most a check of the owner's leagues was measured to use (138 MB).

Left out: a scheduled job that refreshes projections, which the owner ruled not needed on
2026-12-26, since commands rebuild them once nflverse's data is 6 hours old. The player list's
daily fetch followed, as below. The injury statuses stay as fresh as Sleeper's daily player list
([#79](https://github.com/JustinGOrefice/SportsTools/issues/79)). It was tested with made-up
leagues and a stand-in push service, and went to the server the same day. That evening the
owner turned the notifications on from an Android phone, and the test arrived. An iPhone has
not been tried, and the first lineup alert waits for week 16.

The weekly digest followed, built on 2026-12-21 for the last two weeks of the fantasy
playoffs ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)):

- `sportstools digest` puts each league's week in one line, in the reports' own words:
  start/sit's changes and the points they gain, the chance to win the matchup as set and
  with the changes, the chance to win the title, and how many lineup alerts there are.
  Waivers, exposure and bets are left out. `--send` sends it once.
- A lineup that decides nothing this week, with no game in the league's playoffs or in a
  best-ball league, gets the lineup alerts' reason in place of its changes, and its changes
  are not counted. With no lineup that decides anything, as in week 18, nothing is sent.
  When the injury statuses may be out of date, the digest starts with start/sit's warning.
- Since [#590](https://github.com/JustinGOrefice/SportsTools/issues/590), 2027-01-02, the digest
  no longer ends with the error when Sleeper does not give what one league's chances rest on,
  such as the week's matchups. That league's line has its changes and alerts, and says that the
  chances could not be read. The watch waits for them first, for the first half hour of its 3
  hours, and then sends the digest without them. Claude chose that over waiting until its last
  try before the first kickoff, which would leave no time to act on the changes, and no other
  try if a push service could not take it. In a league's playoffs, and after them, missing
  matchups still end the digest, since start/sit reads them there to know whether your team has
  a game.
- `digest --watch` sends it 3 hours before the week's first kickoff (`--lead` changes it),
  to every device with notifications on, as the alerts go, and a tap opened the Leagues page
  until the short notification below. The owner chose the week's first game over Sunday
  morning on 2026-12-21, because week 16 has games on Christmas Day and the Saturday, which a
  Sunday digest would come after. It rests on the news as it stands then, and the lineup
  alerts carry what comes after.
- The store keeps which weeks' digests reached a device, so a restart or a deploy never
  sends one twice. Its new table held only each digest's tag, such as `digest-2026-16`,
  and when it went. The schema moved to version 4. Since 2026-12-22 the same table, with
  the schema unchanged, also keeps what the lineup alerts sent and the devices the digest
  is owed to, as below.
- On the server, `digest-watch` runs it from the same image and volume, held to 768 MB:
  twice the most it was measured to use, 337 MB, as it built the projections from
  nflverse's data on the owner's computer.

It was tested with made-up leagues and a stand-in push service.

Since 2026-12-31 the digest's notification is short
([#388](https://github.com/JustinGOrefice/SportsTools/issues/388)). The owner got one on a phone
that day and could not read the whole of it, since a phone shows only part of a long
notification. The owner chose one short line for each league, none for a league with nothing
left to decide, and a tap that opens the whole digest in the app, in the same words as before.
What the digest works out, and when it is sent, stay as they were. The rest is Claude's choice:

- One function makes both forms from the same reports, and the figures in both come from the
  reports' own functions, so the two cannot disagree. A league's line is, for example, "1 change
  (+9.9), win 7% → >99%, title 7%, 1 alert". `sportstools digest` prints the whole digest, and
  `--send` the notification under it. The watch's log has the notification alone.
- Left out are a league whose season is over, one that has cut your team, and one your team has
  no game in, unless it may still win the title. A playoff bye keeps its line, and so does a
  best-ball league while your team has a game. When no lineup decides anything nothing is sent,
  as before.
- Where a re-seeding league's seeds cannot be followed, and Sleeper has yet to name the teams on
  a bye, a team in none of the bracket's matches was told that it is not in the bracket, a first
  seed too. The digest, `playoffs` and the Playoffs tab now say that Sleeper does not say yet
  which teams have a bye, and the league keeps its line in the notification. A team with a game
  in the first round's weeks has no bye, so it is still told that it is not in the bracket.
- What is measured is characters. Beside the league's name a line is meant to take 60 or fewer: a
  usual one takes about 50, where the whole digest's takes about 175, and the longest of the
  made-up ones takes 68. A name over 24 characters is cut at its end, or in its middle where two
  leagues would then read alike. How many lines a phone shows is up to the phone. The owner
  saw one on an Android phone on 2026-12-31: it fit, and a tap opened the page.
- The Weekly digest page works the digest out when it is opened, with the same function, and says
  when that was. On three made-up leagues of 12 teams it took 3 seconds in week 12 and 8 in
  week 5, about as long as the pages of its reports together, nearly all of it the chances at the
  title. The notification's address names its week, so that a tap in an app left open on the last
  week's digest reads the new one. An app left open since before the deploy has to be reloaded
  once before a tap finds the page.
- "Refresh from Sleeper", `--refresh` and the watches now ask Sleeper once for what the reports of
  one run share, such as the rosters. In that measurement the digest's refresh went from 75 calls
  to 21. Where the cache cannot be written, as on a full disk, each report asks again, as before.
- The lineup alerts' notification is as it was. It has a line for each alert, of about 40
  characters with a short league name, or 90 for a starter in a later round, whose line has his
  kickoff. So a round with several alerts may be too long for a phone in the same way, which is
  left for a change of its own.

Every notification has gone at normal urgency since 2026-12-21, when the owner chose it for
all of them: the lineup alerts, which had gone at high, as well as the digest and the test.
A phone saving its battery, as Android's Doze does, may show one a little late, and the
alerts' check before each round of kickoffs, 60 minutes by default, leaves room for a short
wait. Not for a long one: a phone left still for hours wakes less and less often, and the
push service drops an alert on a starter with a game if it has not delivered it by the
round's first kickoff, after which it is of no use. `push/webpush.py` sets the urgency in
one place, and nothing that sends chooses another. When each notification is sent was
left as it was.

An alert with no game, such as an empty slot or a starter on a bye or with no team, is
sent once a week, so one dropped at a round's kickoff did not come again that week. Since
2026-12-22, when the owner chose it, the push service holds such an alert until the week's
last kickoff instead ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). A
round with alerts of both kinds sends those with no game first, as their own notification
titled for the week, such as "1 lineup alert for week 15", and the watch's log says so;
in a round that starts at the week's last kickoff, both kinds last as long and go
together. When the first of the two reaches no device, the second waits for the next try,
since the round's own starters are sent at every try and would otherwise go twice. At the
round's last try, with no next one, it goes anyway, so an alert on a starter whose game is
about to start is not lost to a failure of the other notification. Since the general retry
below, a first notification that a device's push service could not take is owed to that
device, and the second goes all the same: it waits only when the first could go to no
device at all, as while the devices or the store cannot be read. Alerts with no game
found at a later check of the round go with a tag that names the time of that check, so on
a phone they do not take the place of those an earlier check sent, which are not sent
again. When anything is sent, its urgency and the once-a-week rule are unchanged, and the
Alerts page lists every alert all along. It was tested with made-up leagues and a
stand-in push service.

The watch kept what it had sent only in memory, so one started again, as every deploy
does, sent an alert with no game again, and with the first copy held until the week's last
kickoff, a phone could show both. A round already checked was checked and sent again too,
if it had yet to kick off. The owner decided on 2026-12-22 that the watch keeps what it
sent across restarts, as the digest watch does
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). The store's `push_sent`
table keeps each alert that reached a device, by a tag such as
`lineup-2026-15-alert-["<league>","RB",null,"empty"]`, and each round once its check sent
something that did, such as `lineup-2026-15-round-1797556500`, by each of its kickoffs,
since which kickoffs make a round depends on `--lead`: a watch started again with a longer
one, whose round has taken in a later kickoff, checks it again. A watch reads the week's
tags when the week begins, or when it starts, so it sends no alert with no game, and no
round's notification, a second time; a starter still flagged is sent again before his own
game, as by a watch that kept running. What reached no device is not kept, as with the
digest, so a round that sent nothing is checked again by a watch started before its
kickoff. The tries at a round stay in memory: a watch started between them checks the
round at once, with its tries afresh, as before, and now sends only what no device has
got. So the notification of alerts with no game is tagged by the time of its check, not by
its try, whose count starts again in a watch started again: by the count, a new alert
found then would take the place on a phone of those sent before the restart, which are not
sent again. What cannot be kept, as when the disk is full, is said on the line and kept at
the next check that can. While the store cannot be read, a round due is checked and its
alerts printed, as before, but not sent, since what was sent before cannot be known; it is
tried again as when no device could be reached. The schema is unchanged. It was tested
with made-up leagues, a stand-in push service and a store in a test folder. A watch that
kept its sends in memory alone leaves no rows, so the first deploy of this one in the
middle of a week may send that week's alerts with no game once more.

A device that turned notifications on in the middle of a week never got that week's alerts
with no game: they had gone out already and were kept as sent, so no later check sent them,
even after a restart, though the Alerts page listed them all along. The owner decided on
2026-12-22 that such a device gets them
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). At each round's check, a
device that has not had the week's alerts with no game gets those the check still finds,
leaving out any fixed since, as one notification titled for the week, held until the week's
last kickoff and sent to it alone. The devices that had them get nothing more, and an alert
with no game found later still goes to every device. The store's `push_sent` table keeps,
for each week, each device that has had the week's alerts with no game, by a tag such as
`lineup-2026-15-device-3f2a9c41d07e5b68`: the first 16 hex digits of the SHA-256 of the
device's endpoint, since an endpoint is a capability URL and is kept out of tags and logs.
One tag a device and week, rather than one for each alert it had, is enough for this: a
device turned on since has had none of them, and each found later goes to every device. A
device with no tag that week counts as new whenever it was added, while one that had
notifications on when they first went out gets them with every device, as before, and not
again. With the retry below, a device is kept once a check's notification of new alerts with
no game, or the catch-up, went to it, whether its push service took it or not, since one
that could not is owed it. An alert with no game that reached no device, as when none had
notifications on or every subscription had ended, is in the watch's memory alone, as before;
once the catch-up gets it to a device turned on since, it is kept, so a watch started again
does not send it to every device as new. The notification's tag, `lineup-2026-15-missed`,
names the week alone, so a copy sent again, to a device whose push service could not take it
or after a restart that could not keep the device, takes the first's place on a phone. The
line names a store error that stops both the round's notification and the catch-up once.
These followed an end-to-end check and a review of the change. The rules of #215 hold: while
the store cannot be read nothing is sent; what cannot be kept is kept at the next check that
can; and while the devices cannot be read, the line says so and a new device waits for the
next check. A device turned on after the week's last check gets nothing more that week,
since nothing more is checked, and from the next week is like any other. The web service and
the Alerts page are unchanged, and so is the schema. It was tested with made-up leagues and
devices, a stand-in push service and a store in a test folder. A watch from before this
change keeps no devices, so deployed in the middle of a week after #215's watch sent that
week's alerts with no game, it sends each device those still found once more at its next
check.

A device whose push service could not take a notification, while the push services of other
devices took it, did not get it again: a round was tried again only while no device had its
notification, three times at most, and a device kept as having had the week's alerts with no
game missed a later one for good. The owner decided on 2026-12-22 that any device whose push
service fails gets the notification again at the next try
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). `Notifier.send` names the
devices whose push services could not take it, by endpoint, which is left out of its repr
and of every line; a device that had turned notifications off (404 or 410) is taken out of
the store, as before, and not tried again. Each such device is owed the notification. At
each try, 5 minutes apart, the watch reads the lineups again and sends it to that device
alone, or with the devices owed the same, built from those of its alerts still found by the
rules it was first built by, with the same tag and held until the same time, the TTL counted
from the try. A notification of alerts with a game is tried until its round's first kickoff,
and one with no game, and the catch-up, every 5 minutes until the week's last kickoff,
between rounds too, as corrected on 2026-12-23 below. One whose alerts are all fixed, or
whose device turned notifications off, is owed no more, and the devices that had it get
nothing more. The devices are read once a try, so each of its notifications goes to the same
ones, but none to a device that an earlier one of the try found to have turned notifications
off. Each try's line says what went to how many devices and why some did not, then that they
are tried again in 5 minutes, or "Not sent to 1 device before this kickoff.", or, when the
line names a kickoff before the week's last, "Not sent to 1 device before the week's last
kickoff." While the devices cannot be read, it shows each notification a device is owed as
not sent, and while the lineups cannot be read, it says "What 1 device is owed is tried
again in 5 minutes." when the round itself is not tried again then. The store's `push_sent`
table keeps what a device is owed until it has it, by a tag such as
`lineup-2026-15-owed-3f2a9c41d07e5b68-["lineup-2026-15-1797789600",1797789600,1797789600,[["<league>","QB","<player>","out"]]]`:
the device's digest, the notification's tag, its round's first kickoff, when it is of no
more use, and its alerts. So a watch started again sends it to that device alone, at its
next try or check, and to none that had it. It is kept before the round and the devices, so
a store that fails between them leaves a notification sent twice, not lost. A notification
that reaches a device, or that its push service could not take, settles what the device was
owed of which it holds every alert still found, so a watch started again that sends a
round's notifications anew sends no device an older copy after them. One with the same tag
holds every alert the first held that is still found, as below, so it settles what a device
was owed under that tag. The schema is unchanged. The owner kept four cases as they are: a
device turned on after the week's last check gets nothing more that week; a device turned on
since, at a check that finds a new alert with no game, may get two notifications titled for
the week; turning notifications off and on again gives a device a new address, which counts
as a new device; and an occasional duplicate, when a device missed part of a check's alerts
with no game, was accepted, and is gone, since a device is now kept once a notification went
to it and is owed only what it missed; a store that fails before a watch is started again
can still send one twice, as the line says. The digest watch and the web service's test
notification were unchanged: they read only a send's line, whether it reached a device, and
whether to try again, until the digest followed the same rules (the fifth decision below).
It was tested with made-up leagues and devices, a stand-in push
service answering for each device, a store in a test folder, and the real notifier against a
stand-in push service answering HTTP 500 to one device.

An end-to-end check and a review of the change found these, fixed the same day:
- A watch started again after a store failed to keep a round sent it anew under the same tag
  without the alerts kept as sent, which settled what a device was owed under that tag. So a
  device whose push service had not taken the first lost those alerts, as an alert with no
  game in the week's last round. It was sent a copy with them at first, and now the round
  sent anew holds them, as below.
- A watch started again after a store failed to keep the alerts sent the alerts with no game
  anew under a tag of its own, and then a device that was owed them got the older copy too.
- A device found to have turned notifications off was still sent the try's later
  notifications and copies, since the devices are read once a try.
- While the devices could not be read, a try for what a device was owed said "nothing to
  send.", and the round's third failed try said "Not tried again before this kickoff." then
  that a device was tried again in 5 minutes. It said then that the round's alerts were not
  tried again, and what a device was owed was. Whether those later tries should send the
  round's own was for the owner, who decided on 2026-12-22 that they do, as below.

The owner decided three more cases on 2026-12-22, and they were built the same day
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)):
- **A round's alerts go at any try before its kickoff.** A round whose lineups, devices or
  store could not be read had three tries, and after them only what a device was owed was
  tried. Now every try that reads the lineups and the devices before the round's first
  kickoff sends the round's alerts, as the first would have. The limit of three tries is
  gone, not kept for something else: it only stopped the round's own sends after the third,
  which the decision undoes, and the kickoff bounds the tries already. A round is tried every
  5 minutes, 12 times at most at the default lead, each try reading the leagues from
  Sleeper, well inside the 100 calls a minute the client allows itself, a tenth of Sleeper's
  limit. Kept to cap what a device is owed instead, it would make whether one device gets a
  copy depend on when another failure began. A try that fails says
  "Tried again in 5 minutes.", and the last before the kickoff "Not tried again before this
  kickoff." What a device is owed is tried at the same tries, so the line names it only when
  it is tried at another time, or not at all. The digest watch kept its three tries until
  the fifth decision below.
- **What sending again cannot change is not tried again.** A push service that answers HTTP
  400, 403 or 413, and since the decisions below 401, would get the same request again, so
  the device is owed nothing. The line says why once, with the 403's advice to turn
  notifications off and on again if the key was replaced, then "Not tried again for 1
  device, since its push service refused it." Such a device counts as having had the week's
  alerts with no game, and a new notification still goes to it. An HTTP 429 leaves the
  device owed it, and no copy of anything it is owed goes to it, at that try or later,
  before the time the `Retry-After` asks, in seconds or as an HTTP date, counted from the
  answer, rounded up to a try and at most a week, or before the next try when it asks for
  none; the other devices' tries, and every new notification, go on as before, until the
  owner's choice of 2026-12-23 below. The line says when, as "Tried again for 1 device at
  Sun Dec 20, 12:15 PM EST, as its push service asked.", or that it is not sent, before the
  kickoff or past the week's last. Each wait is kept in `push_sent`, as
  `lineup-2026-15-wait-3f2a9c41d07e5b68-1797790500`, so a watch started again keeps to it,
  since 2026-12-23 for every week, and since 2026-12-25 as the time the push service gave,
  to the second, and not as the try, as below. HTTP 404 and 410 stay a device that turned
  notifications off, and a 5xx, no answer and a timeout are tried again, as before. So is
  any other answer, a 405, 406 or 408 among them: RFC 8030 gives them no meaning, so each
  push service uses them its own way, and some pass; one taken as final could lose an alert
  a later try would get through. A 401 was among them, and a 503's `Retry-After` was not
  read, until the decisions below, nor a 406's until the corrections of 2026-12-23 below. A
  digest that every push service refused was not tried again either.
- **A round sent anew holds its first copy's alerts.** For each notification that reached a
  device or is owed to one, `push_sent` keeps the alerts it held, by its tag, as
  `lineup-2026-15-in-["lineup-2026-15-1797789600",["<league>","QB","<player>","out"]]`, in
  the table's existing columns, so the schema is unchanged. A round's notification sent anew
  under the same tag, as by a watch started again after the store could not keep the round,
  holds every one of them still found, those kept as sent too, so on a phone that had the
  first it takes no line away. The catch-up does the same under its own tag. These rows are
  kept first, then what devices are owed, the alerts, the round and the devices, and the
  store stops at its first failure and keeps the rest at the next check that can, so
  whatever a failing store left, what a device is owed under a tag is among what the tag is
  kept as holding: the copy that followed a round sent anew with fewer is no longer needed,
  and was taken out. A tag titled for the week names its check's time, so no later check
  reuses it, and its rows are kept but not read. A store that kept these rows but not an
  alert that a catch-up was the first to get to a device may show that alert twice on that
  device, in the catch-up sent anew and when a later round sends it as new to every device,
  rather than lose it.

It was tested with made-up leagues and devices, a store in a test folder, and the real
notifier and web push against stand-in push services answering HTTP 400, 403, 413, 429 with
and without a `Retry-After`, and 503.

The owner decided five more on 2026-12-22, and they were built the same day
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)):
- **A 401 is a refusal for good, as a 403 is.** RFC 8292 has a 401 for a request with no
  VAPID signature, and this sender signs every one, so a 401 is a push service's own word
  for a signature it would not take, which the same request would get again. The device is
  owed nothing, and the line says why once, "which refused the service's signature: if the
  key was replaced, turn notifications off and on again on that device", then "Not tried
  again for 1 device, since its push service refused it."
- **A device asked to wait still gets new notifications.** Kept as built: while a push
  service has asked the watch to wait, only the copies of what the device is owed wait. A
  new round's notification still goes to it, as to every device, and so does the catch-up,
  so a 429 at noon on Sunday holds back no alert of the late games. Holding back every copy
  the device is owed at a try, as the change before this one did, holds back no new
  notification: the sends of new notifications read no wait, and a test now says so. The
  owner chose on 2026-12-23 to send such a device nothing instead, as below.
- **A 503's `Retry-After` is a wait, as a 429's is.** A 503 with a `Retry-After` the
  sender can read, in seconds or as an HTTP date, asks the watch to wait, as a 429 does:
  no copy goes to the device before then, the wait is kept, and the lines are the 429's,
  "Tried again for 1 device at Sun Dec 20, 12:15 PM EST, as its push service asked." A 503
  with none, or with one that cannot be read, stays a failure that may pass: it is tried
  again at the next try and holds back none of the device's other copies. A `Retry-After`
  was read only with a 429 or a 503, as RFC 6585 and RFC 9110 give it to them, until a
  406's was too, as corrected on 2026-12-23 below.
- **The latest wait holds.** When a push service asks for two waits, the one it asked last
  holds, shorter or longer, in memory and after a restart: its row in `push_sent` is kept in
  place of the one before, in one transaction, so the store holds one a device, and a watch
  started again reads the last. A 429 that asks for no time asks for no wait of its own, so
  it leaves a longer one it asked for before as it is; one that asks for `0` asks for the
  next try, and replaces it. Since 2026-12-25 the wait kept for a `0` ends as the push
  service answered, as below, while the watch that was answered still sends the device
  nothing more at that try, and tries it at the next. Each try's line says what comes of a
  device once every notification of the try has gone, so a later wait at the same try is in
  it.
- **The weekly digest follows the same rules for each device.** A device whose push service
  refused it for good (400, 401, 403 or 413) is not sent it again, and the line says why
  once. One whose push service could not take it for a reason that may pass is sent it
  again, to it alone, or with the others owed it, every 5 minutes: the notification it was
  first sent, held until the week's last kickoff, or, after a restart, the digest built
  anew. One whose push service asked to wait (429, or 503 with a `Retry-After`) is sent it
  no sooner, rounded up to a try (since 2026-12-25 the wait itself is kept as the push
  service gave it, below), and when that is not before the first kickoff, not at all, and
  the line says so: "Not sent to 1 device, since its push service asked to wait past the
  first kickoff." The devices that had it get nothing more, and one that turned
  notifications off is taken out of the store, as before. It is tried until the week's first
  kickoff, as a round of alerts is until its own, not three times: the digest goes once a
  week, to be read before the first game, and three tries over ten minutes lost it to a push
  service, or Sleeper, down for a quarter of an hour. At the default lead that is 36 tries
  at most, each a request to each device owed it, or, while it cannot be built, a read of
  the leagues. `push_sent` keeps each device the week's digest is owed to, with when it may
  be sent it next, as `digest-2026-15-owed-3f2a9c41d07e5b68-1797546000`, one row a device,
  in place of the one before, and taken out once it has it or is of no more use. These rows
  are kept before the digest's own, so a store that fails between them sends a device the
  digest twice rather than lose it. So a watch started again sends a device owed it the
  digest alone, no sooner than its push service asked, and none that had it. A digest that
  reached no device and is owed to none, as one every push service refused, is still not
  kept, so a watch started again before the first kickoff sends it again; one that a
  device's push service asked to wait past the first kickoff is kept, so a watch started
  again sends that device no copy sooner, under a tag of its own since the corrections of
  2026-12-23 below. A watch with no key leaves the store alone, as the alerts watch does, so
  what a device is owed waits for a watch with the key. A device turned on after the digest
  went to the devices gets nothing that week, where the tries of the whole digest would have
  sent it one. The schema is unchanged.

They were tested with made-up leagues and devices, a store in a test folder, and the real
notifier and web push against stand-in push services answering HTTP 401, 429 and 503 with
and without a `Retry-After`, two waits in both orders, and, for the digest, each answer
the lineup alerts were tested with.

On 2026-12-23 the owner kept four cases as built
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)): a 429 that asks for no time
leaves a longer wait asked for before as it is, while a wait with a time, `0` included,
replaces it; the digest is tried every 5 minutes until the week's first kickoff, 36 tries at
most at the default lead of 3 hours, with no smaller limit; a device turned on after the
digest went to the devices gets nothing that week; and a device turned on between a round's
tries gets the week's alerts with no game at the next try, but not the round's alerts with a
game that went before it was on, which the Alerts page lists. Three older behaviours are
unchanged. Once a round's notifications have gone, its later tries send only what devices are
owed and the catch-up, so an alert first found then waits for the next round's check, and one
on a starter whose game has kicked off by that check is never sent: only the Alerts page has
it. The advice for a 401 or a 403 is said once for each device refused. A round sent again
after a store failure can show twice on a phone, since its notification of alerts with no
game takes a tag of its own.

A review of the change found three more, corrected on 2026-12-23
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)):
- **What a device is owed with no game is tried every 5 minutes, between rounds too.** The
  question the owner said yes to on 2026-12-22 put the retry as one at the next 5-minute
  try, until the week's last kickoff for alerts with no game, but one with no game, and the
  catch-up, were tried only at a round's tries and then at the next round's check, so a
  device whose push service failed through a round's last try waited for that check, days
  later after Thursday night's game. Now, while a device is owed one, there is a try every 5
  minutes until the week's last kickoff, between rounds and after a round's first kickoff
  too. Such a try reads the lineups from Sleeper, as a round's tries do and at the same
  rate, and sends what devices are owed, but none of a round's own notifications, which wait
  for its check, so an alert first found then still waits for the next round's check. Nor
  does it send the week's alerts with no game to a device turned on since that was never
  sent them: that device gets them at the next check, or at the next try of a round while a
  device is owed something, as before. Its line names the next kickoff, as "Checked at Mon
  Dec 21, 9:00 AM EST, before the kickoff at Mon Dec 21, 8:15 PM EST:". A try after a
  round's check and before its first kickoff is a try of that round, as before, and its line
  names that kickoff, even when a kickoff of the round before is still to come. A watch
  started again while a device is owed something tries at once, and a wait a push service
  asked for holds as before: the copy goes at that time even when a round's check comes
  first and sends it none. So a try's line says "Tried again for 1 device in 5 minutes."
  where it said "Tried again for 1 device at the next check.", or the time of the next try
  when that comes sooner, as a round's check, the time a push service asked for, where it
  said "at the first check from" it, and, with no try left before the week's last kickoff
  while the line names an earlier one, "Not sent to 1 device before the week's last
  kickoff." where it said "Not sent to 1 device, since no check is left this week."
- **A 406's `Retry-After` is a wait.** The text above cited Microsoft's 406 as a failure
  that may pass, tried again 5 minutes later, but Microsoft's page on its push service's
  request and response headers, written for Windows apps, gives a 406 to a sender past its
  throttle limit and says to send again after the answer's `Retry-After`. A 406 with a
  `Retry-After` the sender can read now asks the watch to wait, as a 429 or a 503 with one
  does, for the alerts and the digest alike. One with none, or with one that cannot be read,
  stays a failure that may pass. Reading a 406 this way is Claude's choice: none of the
  owner's answers names a 406. Since the owner's choice of 2026-12-23 below, a wait holds
  back everything to the device, so a 406 with a `Retry-After` now holds back what on main
  was tried again 5 minutes later.
- **A digest that reached no device is not said to be sent.** One that a device's push
  service asked to wait past the first kickoff, while no other device's took it, was kept
  under the digest's own tag, so the line after it, and a watch started again, said "The
  week 15 digest was sent at ...". It is now kept under a tag of its own,
  `digest-2026-15-waited`, which keeps a watch started again from sending that device a copy
  sooner, as before, and the line says "Nothing more is sent for week 15." Once a copy
  reaches a device, the digest's own tag is kept as well, and the line says when it was
  sent.

They were tested with made-up leagues and devices, a store in a test folder, and the real
notifier and web push against stand-in push services answering HTTP 406 with and without a
`Retry-After`. The schema is unchanged.

On 2026-12-23 the owner chose to send a device nothing while its push service has asked the
watch to wait, until the wait ends, in place of their choice of 2026-12-22 that such a
device still gets new notifications
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). They chose it after being
told that RFC 8030, the web push standard, has a 429's `Retry-After` say how long the
sender "is requested to wait before it makes another request" to the device, and that a
push service may cancel subscriptions that get too many messages. It was built on
2026-12-24:
- **Nothing goes to a device while it waits.** While a push service has asked to wait, by a
  429, or a 503 or 406 with a `Retry-After`, the device is sent nothing before that time: no
  new round's notification, no catch-up, no copy, and no weekly digest. What it would have
  been sent is owed to it, as a copy is, and goes once the wait ends, if that is before the
  kickoff it is of use until: the round's first, the week's last for alerts with no game,
  and the week's first for the digest. Otherwise it does not get it. The line says "Held
  back from 1 device until Sun Dec 20, 12:15 PM EST, as its push service asked.", or "Not
  sent to 1 device, since its push service asked to wait past this kickoff.", where a copy
  of what it was owed said "Not sent to 1 device before this kickoff." A wait that ends by
  the next try, as one a 429 that asks for no time does, is not said to be asked for, in
  these lines or a copy's: "Held back from 1 device until Sun Dec 20, 12:05 PM EST." The
  other devices are not affected. So a 429 on Sunday at noon that asks to wait past the
  late kickoffs keeps their alerts from that device. Only the two watches kept to a wait
  then: `digest --send` and the web app's **Send a test** sent at once, and kept no wait
  they were asked for, until the owner's choice of 2026-12-24, below.
- **One wait for both watches.** The alerts watch and the digest watch send with the same
  key, so to a push service they are one sender. Each device's wait is now kept in
  `push_sent` as `push-wait-3f2a9c41d07e5b68-1797790500`, by the device alone and for every
  week, one row a device, in place of the one before, and both watches keep to it and write
  it: the alerts watch reads the waits at each try that reads the devices, and the digest
  watch before each send. So a 429 the lineup alerts got holds back the digest, and one the
  digest got holds back the lineup alerts. A wait now holds into the next week, where the
  alerts watch forgot its waits at a new week. Each watch also reads, once a run, the waits
  the alerts watch kept by week before, of any week, so either deployed during one keeps to
  it. While the waits cannot be read, nothing is sent, as while the devices cannot be read.
  A round held back from every device is kept as done with and owed to them, so a watch
  started again sends it when the wait ends, not anew. The schema is unchanged.
- **A wait as long as asked, up to a year.** A `Retry-After` was read as a week at most,
  since no notification was of use for longer. With nothing sent to a device while it waits,
  in any week, a wait cut to a week would end before its push service asked: one of two
  weeks, asked on Sunday at noon, would have let the next Sunday's alerts go. A wait of up to
  a year is now read as asked, and a longer one, as a date thousands of years on, as a year,
  so the watches can count to the time it ends and keep it. A year is Claude's choice.
- **Choices made in building it, not the owner's.** Holding back the digest too, as Claude
  said in answer to the choice, reading "nothing" to take it in, since it goes to the same
  devices with the same key; the shared row and its tag; reading the rows kept by week;
  holding a wait into the next week; the lines' wording; and, for the digest, "again, for 1
  device whose push service could not take it: nothing is sent now." when every device a
  copy is owed to is held back. With nothing sent to a device while it waits, a second wait
  could then come only when both watches sent to it at about the same time, each before it
  knew of the other's; since the owner's choice of 2026-12-24, below, `digest --send` or a
  test sent at about the same time as a watch can bring one too. The owner's choices that
  the latest wait holds (2026-12-22) and that a 429 that asks for no time leaves a longer
  wait as it is (kept on 2026-12-23) are kept then this way: the wait kept last holds,
  shorter or longer, and each watch reads the waits at each send and takes the store's in
  place of its own, so both, and a watch started again, keep to the same one; and a 429 that
  asks for no time is not kept when the store keeps a later wait for the device, which the
  watch reads as it keeps it. A shorter wait kept after a watch's own is kept to from that
  watch's next try: the alerts watch tries a device that waits when the wait it knew ends,
  unless a round's check or another device's try comes sooner, and the digest watch still
  sends a copy no sooner than its own push service asked, though a shorter wait the alerts
  watch kept later holds for the rest. The test of a second wait within one watch, which can
  no longer happen, was taken out, and tests of both watches asked at once added.

It was tested with made-up leagues and devices, a store in a test folder, waits kept by each
watch and read by the other, and the real notifier and web push against stand-in push
services answering HTTP 429 with and without a `Retry-After`, 503 and 500.

On 2026-12-24 the owner chose that `digest --send` and the web app's **Send a test** keep to
a push service's wait as well
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). They chose it after being
told that the two send at once, and that a wait either is given is not passed on to the
watches. Claude recommended it, as it matches the owner's choice of 2026-12-23 and the web
push standard, and a push service may cancel the notifications of a phone that gets too
many. It was built this way:
- **Nothing goes to a device while it waits.** Both read the waits the watches keep, each
  device's latest and those the alerts watch kept by week before, and send nothing to a
  device whose wait is still to come. The line says when it ends: "Not sent: its push
  service asked to wait, and the wait ends at Sun Dec 20, 12:15 PM EST." The other devices
  get it as before, and the line counts the device with them: "Sent to 1 of 2 devices. Not
  sent to 1: its push service asked to wait, ...".
- **A wait they are given is kept for the watches.** A 429, or a 503 or 406 with a
  `Retry-After`, is kept in `push_sent` as the watches keep theirs, as
  `push-wait-3f2a9c41d07e5b68-1797790500`, in place of the device's last, but for a 429 that
  asks for no time, which leaves a later one as it is, as with the watches. So the watches,
  and the next `--send` or test, keep to it. The line says "Nothing more is sent to 1 device
  until Sun Dec 20, 12:15 PM EST, as its push service asked.", and, when the wait cannot be
  kept, that the watches may send to the device before then.
- **Choices made in building it, not the owner's.** Counting the wait from the push
  service's answer, for as long as its `Retry-After` asks, not rounded up to a watch's try
  but up to the minute, so nothing goes to the device before the time the line gives, from
  these or the watches, where a wait kept to 12:14:30 would be given as 12:15 and a send at
  12:14:45 still go; 5 minutes, the time between a watch's tries, for a 429 that asks for no
  time; the lines' wording; giving their times in Eastern time, as the watches' lines do,
  the test's answer included; and, when a send is held back, giving the time a wait ends
  rounded up to the minute, so a send at that time goes, where a wait a watch kept to
  12:15:01 would read as 12:15 and a send at 12:15:00 be held back with the time it gave.

It was tested with made-up leagues and devices, a store in a test folder, waits kept by a
watch, by week before and by these sends, and the real notifier and web push against
stand-in push services answering HTTP 429 with and without a `Retry-After`, and 503 and 406
with one, a store that cannot keep a wait, and a digest watch that keeps to a wait
`digest --send` was given.

On 2026-12-25 Claude changed which time the watches keep for a push service's wait
([#295](https://github.com/JustinGOrefice/SportsTools/issues/295)). Each watch kept the try
at which it would next send the device a copy, the end the push service gave rounded up to
a 5-minute try. `digest --send` and Send a test read that time as the end of the wait, so
they held a device back up to 5 minutes past it and named the later time, and the other
watch held the device back until then too. In a made-up case, a 60-second wait the digest
watch was asked for at 5:15 PM was kept as 5:20, and a test at 5:17 was held back, saying
the wait ended at 5:20. No choice of the owner's asked for that: it was how Claude built the
watches. It was changed this way, how being Claude's choice, keeping the owner's choices
named:
- **The end the push service gave is kept.** Both watches keep the time the wait ends,
  counted from the answer for as long as its `Retry-After` asks, rounded up to a whole
  second, in the same rows as before, as `push-wait-3f2a9c41d07e5b68-1797790500`. A 429
  that asks for no time still leaves a wait until the next try. The rows are read as before,
  so the store on the server keeps working: a wait it kept as a try is a time no sooner than
  its push service asked, and is kept to as it is.
- **Each watch still tries its own copies at its 5-minute tries**, as the owner chose on
  2026-12-22: at the first try once the wait ends, and the lines about those tries read as
  before. The alerts watch remembers the try it picked for each wait it was asked for, so a
  round's check while the wait is on does not put it off. A round's check after the wait has
  ended, though before that try, now sends to the device as to any other, where before it
  held the device back to the try.
- **A wait a watch picked no try for**, as one the other watch or a one-off send kept, or
  its own read back by a watch started again, is kept to until it ends, rounded up to the
  minute, and the device is tried then. The line names that time, as the one-off sends name
  a wait's end, so no line names a time before a wait ends: a wait to 12:07:30 is "Held back
  from 1 device until Sun Dec 20, 12:08 PM EST, as its push service asked." A wait that ends
  in the last minute before the kickoff the notification is of use until, or the digest's
  first kickoff, is the exception: the minute after would be the kickoff, so the device is
  tried as the wait ends, and still gets it, as before this change, and the line names the
  minute the wait ends in, as "Held back from 1 device until Sun Dec 20, 12:59 PM EST, as
  its push service asked." for a wait to 12:59:30 before a 1 PM kickoff. A wait that ends by
  the watch's next try is still not said to be asked for.
- A `Retry-After` of `0` is kept as a wait that ends as the push service answered, so it
  does not hold back the other watch, `digest --send` or Send a test, and it still replaces
  a longer wait, as the owner kept on 2026-12-23. Before, it was kept as a wait until the
  next try. The watch that got it still sends the device nothing more at that try and tries
  it at the next, as before, whenever the push service answered: kept to the second, rounded
  up, the wait would end after the try began for a real push service, which takes part of a
  second to answer, and not for one that answered within the same second.

It was tested with made-up leagues and devices and the real notifier and web push against
stand-in push services: the 5:15 PM case for the digest watch, and the same at noon for the
alerts watch, each with a test 30 seconds into the wait, held back and naming its end, and
one after it, which goes while the watch's copy waits for its try; a wait in the store that
ends partway through a minute, in both watches; a watch started again reading such a wait
back; a wait in the store that ends in the last minute before a kickoff, in both watches; a
`Retry-After` of `0` answered at once and a quarter of a second later; a wait that ends
before a round's check whose try is after it; and the tests that kept the rounded try,
changed to keep the end.

The player list's daily fetch followed on 2026-12-21
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), so that the alerts' check
before the 1 PM games reads injury statuses minutes old:

- `sportstools refresh --watch` fetches Sleeper's player list each day at a set time, 11:40
  AM Eastern unless `--at` says otherwise. The owner chose 11:40 on 2026-12-21: after the
  inactives for the 1 PM games, out at 11:30, and before the alerts' check at noon. Every
  other command reads that copy from the cache, the alerts and the digest included. Before,
  whatever needed the list first after it turned a day old fetched it, so its time drifted.
- It keeps Sleeper's rule: never two fetches within 24 hours, whoever made the last. A fetch
  later in the day than the set time, by a retry or by another command, is followed by one
  24 hours after it, so that a day of games almost always has a list under a day old. The
  time is moved back with one gap longer than 24 hours, which the watch takes on a Tuesday
  or a Wednesday, the days without games most weeks. It was built that way on 2026-12-21,
  and the owner chose on 2026-12-23 to keep it.
- The watch keeps the time of its next fetch in the cache, and until then every other
  command reads the cache's copy, even one over a day old, rather than fetch the list itself.
  Without that, the review found, opening the web app on a Tuesday evening and again on the
  Wednesday, in the longer gap, left the watch fetching in the evenings through Sunday, and
  the noon check reading the list from the night before. Five minutes after a fetch the
  watch planned and has not made, as when it is stopped, the others fetch the list as
  before. In a week with a game on a Tuesday or a Wednesday, such as on Christmas when it
  falls on a Wednesday, as in 2024, a move back that day leaves that game's check with a
  list over a day old, which its report says.
- A failed fetch is tried again 5 minutes later, three times, the last at 11:55, before the
  noon check, then every 30 minutes. While Sleeper says it is the offseason (taken to be the
  season type "off", which its documentation does not list), nothing is fetched.
- The list is kept in the cache as Sleeper sent it, checked as JSON but not read into
  players. The cache gained a write for such text, and a read of when an entry was stored
  from the start of its file alone. On a made-up list of 13.5 MB, over twice Sleeper's, the
  fetch peaked at 117 MB on the owner's computer, where reading it into players peaked at
  143 MB.
- `sportstools refresh` on its own fetches the list once, if the last fetch is a day old.
- The weekly digest goes 3 hours before the week's first kickoff. Before a Thursday night
  game it has that day's list. Before a 1 PM kickoff it goes at 10 AM, with the list from
  11:40 the day before, about 22 hours old, and the alerts at noon carry the newer one.
- On the server, `refresh-watch` runs it from the same image and volume, held to 256 MB,
  with no settings of its own.

Since 2027-01-01 an answer with no player in it that can be read, such as an empty object or
an error sent with status 200, is never kept, by the watch or by any other command
([#433](https://github.com/JustinGOrefice/SportsTools/issues/433)). The last good copy, up to
a week old, is used in its place. Before, such an answer could replace that copy for a day.
Whether Sleeper ever sends one is not known.

Since 2027-01-01 a cache that cannot be written no longer lets every command fetch the list
([#434](https://github.com/JustinGOrefice/SportsTools/issues/434)). Before each fetch the client
writes a note to the cache and reads it back. Where that fails, as on a full disk, it does not
ask Sleeper, and uses the copy it has, up to a week old, or stops with an error that says why.
Where there is room for the note but not for the list, the note says that the list was fetched
and lost, and none is fetched for a day. A fetch that fails holds nothing back. The watch goes by
the same rule, so it too fetches nothing while the cache cannot be written, and tries again as
after any failure. Two commands that find the list a day old at the same moment can still both
fetch it. On Windows a file that another program has open cannot be replaced, so the cache tries
for up to half a second before it gives the list up. A note dated over a day ahead, from a clock
that was wrong, holds nothing back.

It was tested with made-up players and a stand-in for Sleeper. Whether Sleeper's list shows
the game-day inactives by 11:40 has not been checked: comparing the noon alert with the
news on a Sunday would say.

Removing a bet logged by mistake followed on 2026-12-21
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), from the Bets page and the
command line:

- `sportstools bets remove 3 --reason "logged twice"` takes any bet out of the log, open or
  settled, and the Bets page offers the same under every bet, after asking why. The reason
  is required on both. The answer repeats the bet as `bets list` shows it and says where it
  is kept.
- On 2026-12-22 the owner asked the command line to ask first, as the page does. `bets
  remove` shows the bet and asks `[y/N]`, and only `y` or `yes` removes it. `--yes` removes
  it without asking. The answer is read wherever the command has an input, `docker compose
  exec -T` included; with none, as with `ssh -n` or `< /dev/null`, it removes nothing and
  says to add `--yes`. The log is not held while the question waits, since the web service
  and the watches change it too, so a bet that changed meanwhile is refused as the page's
  is, and one removed meanwhile is said to be, whatever the answer.
- The same day the owner decided that Ctrl+D at the question exits without changing
  anything. At a terminal it means no, as Ctrl+C and `n` do, even after a `y` typed without
  its Enter. Typed through `exec -T`, or `ssh` without `-t`, it cannot be told from no
  input at all, so there it removes nothing, as no input does, with the warning below.
  Without a terminal, an answer the input's end rather than a line end ends is no too, as
  `printf y |` gives it and as `y` then Ctrl+D twice arrives through `exec -T`. There one
  Ctrl+D after `y` only passes the `y` on, so an Enter after it still completes `y` and
  removes the bet.
- Later that day the owner decided that `bets remove` with no input should warn, or exit 1,
  as it was not used correctly. Where the input is not a terminal and ends before any
  answer (`< /dev/null`, `ssh -n`, an empty pipe, or Ctrl+D typed through `exec -T`, which
  cannot be told apart), nothing is removed and the command exits 0, with a warning on
  stderr that says to add `--yes`. An input the command itself cannot read at all, closed
  with `<&-`, opened only for writing as nohup leaves it, or closed since the command
  started, is an error with exit code 1, which says the same. With `<&-` the question is
  not shown, since nothing could answer it. Through `exec -T`, `docker compose` reads the
  input in the command's place and passes on only its end, so there such an input warns.
  Ctrl+D at a terminal stays a plain no, with no warning, as do Ctrl+C, any answer but `y`
  or `yes`, and an answer with no line end.
- The bet's whole row moves to the log's history, `bets.history.csv` beside `bets.csv`,
  with when it was removed and the reason. So the log and its history together keep every
  bet in full, as the legal rule above now says. Each row of the history is one change, a
  `change` column saying which, so a changed result keeps a bet's earlier row there as
  `resettled`, a bet corrected as `corrected`, one matched to its game as `matched` and a
  prop given its player as `named` (all below).
  The history is only added to, under the log's lock, and goes back to as it was if the
  log cannot be written.
- The page sends the version of the bet it showed, a short hash of its row, and the
  service refuses with 409, changing nothing, when the bet has changed since, such as by
  settling from the command line or a closing price read. The page then shows the bet as
  it is now. A write from the page refuses what its form was not offered for.
- A bet's number is never given to another: `bets add` and `bets import` count the
  history's numbers too. The closing-price watch tells bets apart by when they were
  placed as well as by number, so a number reused by hand is not taken for a bet already
  read.
- The nightly backup takes the history with the log.

Left out: settling a bet again from the page, which followed on 2026-12-22, and correcting a
bet's other fields, which followed on 2026-12-23 (both below). It was tested with made-up
bets.

Changing a settled bet's result followed on 2026-12-22
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), since settling is two taps
on a phone and a wrong result is easy to pick:

- Under each settled bet on the Bets page, **Change result** opens the settle form at the
  bet's result, and a cash-out's payout, with a box for the reason. On the command line,
  `bets settle` on a settled bet does the same and needs `--reason`. The reason is
  required on both, and an open bet is settled without one.
- The bet's row as it was goes to the log's history first, as `resettled`, with when it
  was changed and the reason, so the log and its history keep every result a bet had. The
  answer says what it won or lost before and now.
- The bet keeps the settle date it had, so a result changed in January stays in the year
  it settled, unless `--on` gives another, which the answer says, with the year's summary
  it moves to. A bet that keeps its result keeps its payout too, such as a dead heat's,
  unless `--payout` gives another. A bet settled again just as it was is left as it is,
  with nothing kept.
- The settle form sends the version of the bet the page showed, for an open bet too, in
  place of settling only a bet still open. A bet changed since, such as by settling
  elsewhere or a closing price read, is refused with 409 and the page shows it as it is
  now, with what the service said. A refused change keeps what was picked and typed; an
  open bet settled elsewhere meanwhile shows the result it has, to pick again, and stays
  among the open bets until the page is left.

It was tested with made-up bets.

Since 2027-01-01 settling an open bet also says when it counts from and the year's summary
it is in ([#442](https://github.com/JustinGOrefice/SportsTools/issues/442)). A bet settled
with no `--on` counts from that moment, so one on a December 31 game settled the next
morning went in the new year's record, and the answer did not say so. The owner chose that
day to keep that default and say the date, since the log does not know when the book settled
a bet, over dating it by its game's start. When the game started in an earlier year and no
date was given, the answer adds the command that moves the bet there. That a parlay goes by
the last of its games in the log is Claude's choice. The Bets page says the same, command
included, as its form has no box for the date. It was tested with made-up bets.

What merged from #204 to #226 went to the server together on 2026-12-23, after a backup:
the bets, alerts, digest, waiver and promotion changes of those days, and `refresh-watch`,
which joined the services there. No setting was added. It went before week 16's digest and
its first check of the lineups, so the new alerts watch, which starts with nothing kept as
sent, had nothing of that week's to send again. The first digest and the first lineup alert
to reach a phone wait for that week.

Correcting a bet's details followed on 2026-12-23
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), with the defaults the owner
approved first. Claude added four points in building it: `--clear`, the closing-price watch
knowing a bet by its side, refusing a time still to come, and the form sending only the
boxes that changed. As built:

- `sportstools bets edit 2 --stake 25` corrects any of a bet's book, odds, stake, boost,
  boost cap, bonus bet, time placed, pick, line, player and note, and `--clear` takes out
  one it can do without. Under every bet on the Bets page, **Correct bet** does the same,
  in a form that starts from the bet as the log has it. The game, the sport, the market and
  a parlay's legs stay: a bet wrong in one of those is removed and added again.
- An open bet and a settled one are corrected alike, but a settled bet needs the reason.
  What it won or lost is worked out again from what the bet now says. A payout that was
  given, such as a cash-out's or a dead heat's, stays, and the answer says so. The answer
  shows each detail as it is now and as it was, so nothing asks "are you sure?" first.
- The bet's row as it was goes to the log's history first, as `corrected`, with when and
  why. A version of the tool from before this cannot read such a row, as one from before
  `resettled` cannot read that.
- A closing price is read for one side at one book, so changing the book, the pick or the
  player clears it, and the form says so first. Changing the line cleared it too, until
  the owner chose on 2026-12-23 that a main spread or total keeps its price when only its
  line is corrected: the book lists one closing line for each side, read whatever the
  bet's line, and the line as corrected is compared with it, as after a fresh read. An
  alternate line's price is read at the bet's own number, and a player prop's at the
  nearest of the lines a book lists him on, so a line corrected still clears theirs. A
  price cleared can be read again until the game kicks off. The closing-price watch,
  which knew a bet by its number and when it was placed, knows it by its side too, so it
  reads that price again if it looks at the log, every five minutes, before kickoff. A
  parlay's price is made of its legs', so only its book clears theirs. Three things were
  Claude's choices while building: the answer says the price was kept, and for a price
  imported without its closing line, that only the prices are compared, since there is no
  closing line to compare the bet's with; a line taken out of a bet not matched to its
  game, which can do without it, keeps the price too, and the answer says the bet has no
  closing-line value until it has its line again; and the watch leaves a main spread's or
  total's line out of a bet's side, so a line corrected does not make it a new bet to the
  watch.
- A bet matched to its game was placed before kickoff, so a time after it is refused, as is
  a time still to come. A bet in the owner's own words can have been placed in play.
- The form sends the version of the bet the page showed, as settling and removing do, and
  only the boxes that changed, so a time placed keeps its seconds unless it is changed.

Three faults went with it. Importing a file again added a bet a second time once the one in
the log was corrected, by hand until then: the history's earlier rows are matched too, each
bet still standing for one row, with the rows shared out so that none is left over when two
bets have come to read alike. `bets player`, naming another player in place of one, kept the
closing price read for the first and no record of the change: it now clears that price and
keeps the earlier row, as `bets edit` does. And a stake under half a cent was taken but
written as 0.00, which then stopped the log from being read: amounts are now kept to the
cent from the start, so it is refused.
Where the answers sent the owner to the log's columns, as for a time placed wrong, they now
name `bets edit` or Correct bet.

As the owner chose on 2026-12-23, `bets player` asks for `--reason` when it replaces the
player on a settled bet, as `bets edit` does, and keeps the reason with the earlier row.
Naming the player of a prop logged without one replaces nothing, so it needs none. A reason
given where none is needed is kept too, as `bets edit` keeps one for an open bet, which was
Claude's choice while building. No form on the Bets page replaces a settled bet's player
without a reason: **Name its player** is offered only for an open prop without one, and
Correct bet needs the reason on a settled bet, as `bets edit` does.

Left out: matching a bet to its game, and naming a prop's player for the first time, also
change what an import knows a bet by, and kept no earlier row, which followed (see below).
It was tested with made-up bets.

Matching a bet and naming its player keep the earlier row too, since 2026-12-23
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), as the owner chose:

- `bets link` and **Match to its game** put the bet's row in the owner's own words in the
  log's history first, as `matched`, and `bets player` and **Name its player** put a prop's
  row without its player there, as `named`. Neither asks for a reason, and the answer says
  where the row is kept, as after a correction.
- So importing the file a bet came from no longer adds it a second time after either. Until
  then it did when the file named the game, the pick, the line or the player otherwise than
  the matched bet does.
- A version of the tool from before this cannot read such a row, as with `corrected`.

Left out: matching a parlay's leg (`bets leg`), settling an open bet and keeping a closing
price keep no row, since none of them changes anything an import knows the bet by. A bet
matched or named before this has no earlier row, so importing its file again can still add
it. It was tested with made-up bets.

These earlier rows and the corrections above went to the server together on 2026-12-23, a few
hours after #204 to #226 and after another backup. No service or setting was added. Once a
bet there is corrected, matched or named, the server can't go back to a version from before
them.

Logging a bet the promotions recommend, from the Promotions page, followed on 2026-12-23
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). The owner said yes that day
to a **Log this bet** button under each recommended promotion. The buttons for the hedge and
the first bet, and the odds and the stake left for the owner to change, were Claude's choice
in building it:

- Under each best play is **Log this bet**, and under its hedge **Log the hedge**. When the
  hedge is for a bet other than the best play, that bet has **Log the first bet**. The form
  opens with the report's odds and stake. It says first that the owner places the bet
  themselves in the sportsbook's app, and that this only records it: it places no bet and
  reaches no sportsbook.
- `promos/plays.py` turns each recommended bet into the log's fields: its game by the odds
  provider's id, so `bets close` and its watch read its close, the promotion's name as its
  note, and the boost with its cap or the bonus-bet mark. A parlay across games is logged
  with every leg matched. A leg in another sport than the first keeps its own (`sport` on a
  leg), so each close is read in the right sport. A version of the tool from before this
  can't read a log that holds such a leg.
- Every kind that recommends one bet has the button, futures and props among them. A deposit
  match and a bet-and-get over several bets have none, since their wagering is no one bet,
  and the page says so. A futures bet gets no closing price, as before. A boosted price is
  logged at the boosted odds, since the promotion gives no price before the boost, so its
  closing-line value counts the boost.
- `POST /api/promos/log` works the promotion out again from the prices kept and finds the bet
  by a hash of its game, side, line, book, promotion and boost. It leaves the price, the
  stake and the kickoff out of the hash, since the owner gives the first two and a moved game
  is the same game. So is a line the book now shows as an alternate one, and a parlay whose
  legs kick off in another order. A bet no longer recommended is refused, in words that say
  how to log it by hand.
- A play with a negative expected value is logged too, since the log should hold every bet
  placed, and the page still says it isn't worth using. A boosted or bonus bet over the
  promotion's stake, or outside its odds, is logged with a line to check that the app applied
  the promotion.
- A bet in the log already for the same promotion is refused with its number, so a double
  press logs it once, and the page says so in place of the button.
  Since 2026-12-31 a side or a player typed in another case is the same bet too
  ([#394](https://github.com/JustinGOrefice/SportsTools/issues/394)): a parlay typed in by
  hand was offered again once its last leg was matched, if a prop's side was "over" for "Over".
- A parlay with a leg no closing price is read for, such as who wins the first half, says it
  gets none. Its other legs are then not read, since those reads would cost credits for
  nothing.

Left out: a refund or a reward earned (a no-sweat bet's, parlay insurance's or a
bet-and-get's), which the log has no place for. It was tested with made-up prices and a
stand-in for The Odds API, and has not yet been used against the owner's promotions.

What merged from #231 to #315, 59 pull requests, went to the server together on 2026-12-26
at about 12:20 PM Eastern, after a backup of the bet log, the promotions and the bankroll
rules, checked against the live files and found to match. It held the end of a season and
the start of the next, week 18, the offseason's waivers, a dynasty league's values between
seasons, the moved teams' old names, the full-point spread setting and its test, and how far
week 1's projections miss ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)),
the rookie picks ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), the median
game and best-ball leagues ([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)),
guillotine leagues ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290)), bonus
bets at the close, open parlays in the stake limits and the odds limit
([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)), the NBA and college
parlays ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)), and Log this
bet, a main line's fix keeping its closing price and the push services' waits
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)), with the waiver targets'
injury cover and bids, the trade analyzer's cover and a fix for a team that lists a player
twice, new figures and fixes in the reviews, six changes to the docs and two updates of
dependencies. No service, no setting on the server and no change to the store's schema came
with it: the compose file changed only in its comments. It went with no open bet waiting for
a closing price and three hours before the lineup check's next round, on the Saturday of
week 16, so no closing price was missed. The week 16 digest, which the digest watch recorded
as sent on 2026-12-24, was not sent again, and the alerts watch resent nothing. The web
service was healthy within a minute, and every watch started as before.

Once a parlay with a leg in another sport than its first is logged from the Promotions page,
the server can't go back to a version from before #239. A page left open from before the
deploy can't log a same-game parlay: its request is refused and nothing is written, so the
app is to be reloaded on each device. A same-game parlay logged before #239 is still not
known as logged, as Phase 5 says. Still to be seen on the server after it: Log this bet used
against the owner's own promotions. Week 17's digest, the first with the new work, reached the
owner's phone on 2026-12-31, and what it showed is under "The weekly digest followed" above.

What merged from #316 to #337 followed the same day at about 5:10 PM Eastern, and #338 at about
6:27 PM: the draft assistant's command, team defences and individual defenders, a player on
injured reserve in the values, and the backtest's work. Each went after a backup that matched
the live files, with no open bet, and with no new service, setting on the server or change to
the store's schema. #339 changes only VS Code's settings, so nothing on the server needs it.

The later merges went up in three more deploys, each in the same way: at about 9:57 PM on
2026-12-26 up to #342, with a finished week graded once every game's statistics are in; at about
11:10 PM on 2026-12-27 up to #351, with the Draft page and the forecast its board ranks players by;
and at about 11:22 PM that night #352, with the new later-season values, the pick scale and the
60-point margin. None brought a new service, a setting on the server, a dependency or a change to
the store's schema. After each the web service was healthy within a minute and every watch started
as before. After the last, `values` run on the server gave the owner's rookie picks the same total
as on the owner's computer. The Draft page has yet to follow a real draft on the server.

Two more followed in the same way on the morning of 2026-12-28: at about 4:53 AM up to #355, with
the kickers' harder pull (#354) and SGP+ and SGPx; and at about 5:04 AM #357, with the spread that
the kickers' later values count. Neither brought a new service, a setting on the server, a
dependency or a change to the store's schema.

What merged after that, up to #375, followed at about 7:01 AM the same day: every leg of a typed
parlay matched (#358) and a repeated one refused (#359), a fair chance at the close for a prop on
an alternate line (#372), a parlay under each player it has a leg on in the exposure view (#373),
the bankroll rules in the same-game price check (#374) and Eastern time on the league side (#375).
It brought no new service, setting, dependency or change to the store's schema either.

What merged after that, #378 to #381, went up on 2026-12-31 at about 2:07 PM Eastern: the wiki
(#378, #379), whether the backups and the watches still run (#381, below) and the chance of a push
in the promotions (#380). It added one small volume, for the off-server copier's file, and no new
secret or change to the store's schema. All seven containers came up, every line under Backups and
watches on the Settings page read as well, the off-server copy went through at once, and a request
without a certificate was still refused. The notification that a service is overdue has not been
seen on a real phone.

Two more followed the same day at about 3:07 PM Eastern: the mark on the lineup alerts and the
weekly digest while every push service refuses them (#382, below) and an alternate spread's
pushes counted by the game's own spread (#383). They brought no new setting, secret, volume or
dependency and no change to the store's schema, and every line under Backups and watches read as
well. But no device had notifications on, as below.

The page's flag for that, and the way to turn a dropped phone back on (#384, below), followed at
about 3:56 PM Eastern. It too brought no new setting, secret, volume or dependency and no change
to the store's schema. Every line on the Settings page read as well, and one phone had
notifications on.

The digest's short notification (#389), the open reserve spot before a drop (#387) and the updates
of the Python and web packages (#385, #386, #391) followed at about 7:27 PM Eastern, with no new
setting, secret or volume and no change to the store's schema. Every line on the Settings page read as well. A digest sent by
hand a few minutes later went to the one phone with notifications on. It still had a line, "no
players", for a league whose season was over, which should have been left out
([#396](https://github.com/JustinGOrefice/SportsTools/issues/396)):

- Sleeper showed the owner's team in it without players, and the alerts, the start/sit calls, the
  matchups and the playoffs each asked whether the team had players before whether the season was
  over. `waivers` and `values` already asked in the right order.
- Each now asks whether the season is over before it says that a team has no players
  (`why_empty` in `lineup/alerts.py`), so the league is left out of the notification, and a
  digest with no other lineup to decide is not sent. In a finished league with a bracket,
  `playoffs` names the winner to a team without players too, or says that the season is over
  where the bracket has no winner.
- A team in a league still to be played, or one that has yet to finish its draft, is still told
  that it has no players, and keeps its line. One that Sleeper has cut is still told that first,
  until Sleeper lists the league as complete.

That fix (#398) went up at about 9:59 PM Eastern the same evening, with what had merged up to #416:
the playoff weeks that count (#409), the reserve spot on a playoff bye (#416), King of the Court
(#399), bonus bets on alternate lines (#397), a logged parlay known however a leg was typed (#395)
and followed to another day (#401), what the app says when it cannot reach the service (#406), and
newer container images (#407, #411). It brought no new setting, secret, volume or dependency and
no change to the store's schema.

What merged after that, 34 pull requests from #408 to #520, went up on 2027-01-01 at about 1:44 PM
Eastern:

- Smart bets in a sport the page lets you choose, logged from it (#408) and sized by what is open
  (#421, #424, #514), a bet logged once when its form is sent twice (#511), and what the app says
  once an answer was lost (#414, #508).
- The bet log's check for a quote mark left open (#513), cents in the bankroll rules (#492), the
  year a settled bet counts in (#461) and the day a boosted price needs (#451).
- Players who are out or on reserve, counted again from the week they may return (#419, #428,
  #460), and this week's injury statuses kept after an earlier game with no score (#453).
- Drops for a pickup who has played (#422), two faults in the playoffs (#420, #452), and a season
  taken as finished from January 12, not February, when the values are fitted again (#426).
- What is kept of Sleeper's player list, and how often it is asked for (#454, #455).
- A Promotions page that only reads its file (#517), logging out while the store is busy (#518)
  and a device that cannot be sent to (#516).
- The limits on each container (#510), the pinned images (#469) and a limit on the size of a
  request (#515), for which Caddy was restarted as well.
- The rest changes nothing that runs there: #413, #457, #458, #459, #509, #512 and #520 are
  research, docs and CI.

The store's schema did not change, and no secret, setting or volume was added. The new image was
first run under its new limits on a copy of the server's data: it read the bet log whole and built
the values, the waiver targets, the exposure view, the digest and the lineup alerts, and the copy
was deleted. The web service was then healthy within a minute, every line on the Settings page read
as well, the off-server copy went through at once, one phone had notifications on, and a request
without a certificate was still refused. Still to be seen on the server after it: a lineup check
and the player list's fetch under the new limits, first due on 2027-01-02.

One list of the owner's sportsbooks (#521) and BetMGM (#522) followed the same day at about 3:30 PM,
after the same backup, run on a copy and checks. They brought no new setting, secret, volume or
dependency and no change to the store's schema. Once a bet at BetMGM is logged, a version
from before #522 refuses the whole log. After that bet is removed it reads the log again, but it
can't add or remove a bet, since the history keeps the row.

Two more went up that evening, after the same backup, run on a copy and checks. At about 6:28 PM:
Fanatics in the bet log (#525), a limit on how many connections the web service keeps open (#526)
and newer versions of FastAPI and nflreadpy (#523). At about 6:54 PM: the check of a price typed in,
as a command (#530) and as a page (#531), with changes to CI alone (#527, #529). They brought no new
setting, secret or volume and no change to the store's schema. What holds for a bet at BetMGM holds
for one at Fanatics: once it is logged, a version from before #525 refuses the whole log.

The six fixes of that evening (#534 to #539) went up at about 10:14 PM, the same way. They brought
no new setting, secret, volume or dependency and no change to the store's schema. Three more
sets went up on 2027-01-02, the same way, and brought none either: #547 to #553 at about 12:08 AM,
#562 to #569 at about 2:38 AM and #577 to #583 at about 4:47 AM.

Since 2026-12-28 the league side shows Eastern time, as the betting pages, the notifications and
the watches did already ([#364](https://github.com/JustinGOrefice/SportsTools/issues/364)):

- The league pages, the league commands and the login's end date used the time zone of the
  computer they ran on. The server's image sets none, so there a 1 PM kickoff read as 6 PM UTC
  and a Sunday night game as Monday. The league pages' clock was on UTC there just before the
  deploy of 2026-12-28, and on Eastern time after it. On
  the owner's computer the zone came as an offset fixed when the command ran, so in the week the
  clocks change a kickoff after the change was an hour out, and Windows spelled it "Eastern
  Standard Time" where the betting pages say "EST".
- One clock (`clock.py`) replaces the three that the service, its login and the command line had,
  and the service and the command line each turn it into Eastern time in one place.
- The day is Eastern too. `backtest` and `age-curves` choose their seasons by it, so on a
  computer set to UTC the last evening of August or January no longer counts as the next month.
- The Backtest page gave the time of a run in the browser's own zone. It now gives Eastern time,
  with its zone. No other page words a time itself.
- Claude's choices: the clock itself runs on UTC, so that a login still lasts exactly 30 days, and
  what the service keeps for some minutes or hours is kept that long, across a clock change; the
  two warnings that say when an older copy of the player list or the schedule was kept, which gave
  it in UTC, give it in Eastern time, as `2026-12-28 05:04 EST`; and the backups stay in UTC, which
  they say.
- Python counts between two times in one zone by the clock's hands alone, so three lengths of time
  were an hour out over a clock change, and are counted in UTC now: how long a push service may
  hold a notification, which could end an hour before the kickoff it was of use until; a wait that
  a push service asks for; and the window of `bets close --within`. Two are left, where an hour
  matters little: the day that `bets close --watch` looks back for a game that moved, and the 3
  days that a game's statistics are waited for.

**Whether the backups and the watches still run**, built on 2026-12-31
([#369](https://github.com/JustinGOrefice/SportsTools/issues/369)). Each failure went only to its
service's log on the server, so a watch that had stopped looked the same as one with nothing to
say, and nobody had looked at whether the copies off the server arrive.

They do: on 2026-12-31 every nightly archive since 2026-12-21 was in the bucket, the newest at the
same size as on the server, and the copier had logged no failure.

- The nightly backup and each watch keep a small file in the data folder after every look, with
  when it looked, when it looks again and when a look last went well (`services.py`). The backup
  adds when the newest archive was made, whether there was nothing to back up and the hour it backs
  up after. The files hold times and flags alone. They are not a table in the store, since a new
  version of its layout would make an older image refuse the whole store, logins included, after a
  rollback.
- The copier has no Python in its image, so its loop writes when a copy went through to a volume of
  its own, which the web service and the two watches that send notifications read. The data volume
  stays read only to it.
- The Settings page has a line on each, the last backup first, then the copy off the server, then
  each watch. One that needs a look is marked, and says what is wrong and which log shows why.
- The owner chose on 2026-12-31 that an overdue one also sends a notification to the phone. The
  lineup alerts' watch sends it, for every service but itself, and the digest's watch the one on
  the alerts' watch, and on the rest too while that one has stopped. They take the page's lines, so
  the two never disagree.
- The owner chose on 2026-12-31 that the page also marks the lineup alerts and the weekly digest
  while every device's push service refuses their notifications, as once the key was replaced.
  Until then both lines read fine and only the logs on the server said so, so the alerts could have
  stopped reaching the owner unseen. The line says since when, and to turn notifications off and on
  again on each device and send a test. Built that day.
- The deploy of that found that no device had notifications on, which the page gave only as "No
  device has them on yet." The store had last changed on 2026-12-24 at 7:15:05 PM Eastern, the
  moment of that evening's lineup check, so the owner's phone was most likely taken out then, after
  its push service answered 404 or 410: that day's logs are gone. Nobody noticed for a week. The
  owner chose on 2026-12-31 that the page flags this too, with when the last phone was dropped and
  how to turn it back on, and that turning notifications off yourself does not. Built that day.
- When both of those watches have stopped, or the whole server has, nothing can be sent. A check
  from outside the server would see that, and is not built, as it would need another service.
- CI runs all six services from the compose file, and reads their lines as the web service does.

The rest is Claude's choice:

- **When one is marked:** 30 minutes past the time it should have looked again; 2 hours with no
  look that went well, not counting time in which it did not run at all; a newest archive over 28
  hours old, since one made by hand just after midnight UTC is followed by one up to about 27 hours
  later, or as many hours more as `--hour` is after 3; and 3 hours with no copy, which runs every
  hour. A copier that has never had one go through counts from when it first started. One with no
  bucket set is not marked, unless copies had gone through, as `offsite.env` may have been lost.
- **What counts as a problem of a watch's:** what it could not read or keep, and a try it died in,
  until a later try goes well or the week has none left, so that the looks which only wait do not
  hide it. A closing price lost to a short outage counts until The Odds API's list of games, which
  is free, can be read again. It counts until a price is read, however long no bet waits for one,
  when the credits are used up, the key is refused, the bet log cannot keep the price or a second
  outage in a row loses one: with one bet a week, no look would say so otherwise. An offseason, a
  week with no games and a push service that is busy or cannot be reached are not problems.
- **When every push service is said to refuse:** once each device with notifications on was
  answered HTTP 400, 401, 403 or 413 the last time its push service took or refused one, whoever
  sent it, a test from the app included. One that is busy or cannot be reached changes nothing. One
  device of two is not marked, nor is having no device when none was dropped, or no key, which the
  page says already. The time named is when the last of them was first refused, as another got them
  until then. A watch that has stopped or keeps failing says that instead.
- **How it is kept:** `Notifier.send`, which every notification goes through, keeps the first
  refusal of each device in the store's `push_sent`, as `push-refused-` and a digest of its
  endpoint, until one goes through, or the device is taken out or turned on anew. So the store's
  layout is unchanged, and an older image still reads it after a rollback. A store that cannot be
  written fails no send, and one that cannot be read marks nothing. A device turned on anew after
  the key was replaced has the service take out the address it had with the old key first, since no
  button could once its browser had dropped it, and it would go on counting as a device refused.
- **When the last device is said to be dropped:** once a send, a test from the app included, was
  answered 404 or 410, or found that the address or a key kept for the device could not be used,
  and taking that device out left none with notifications on. The line says which. One dropped
  while another is still on marks nothing, by the same rule as a refusal: every device must be out
  of reach. It lasts until a device is turned on, or turned off in the app, as the owner then knows. A
  push service does not say why a subscription ended, so a phone whose owner blocked notifications
  in the browser's settings or its own is marked too, and the wiki says how to take that away. The
  part on notifications says when the last was dropped as well, and "No device has them on" in place
  of "yet", which was not true once one had.
- **How that is kept:** in `push_sent` too, as the one tag `push-last-dropped`, or
  `push-last-unusable` for an address or a key that could not be used, in the same write that takes
  the device out. The store has one way to take out a device turned off in the app and another for
  one that a send found to have ended or could not send to (`turn_off_device` and `drop_device`),
  and only the second keeps it. An older image, as after a rollback, may know nothing of the tag.
  A device turned on and then off again there leaves no trace in the store, so once the newer image
  is back the page still says that the last was dropped, until a device is turned on or off in it.
- **The buttons work on the phone that was dropped,** whose browser may still hold the subscription
  that ended. The page went by the browser alone, so it could show the phone as on, and turning
  notifications on gave the service the same ended subscription again. Now the page asks the service
  whether it has this device, by its address in the body of a request, which no answer and no log
  names, and goes by the browser only when the service cannot say. Turning on always makes a new
  subscription, and takes the old one out of the service first where it has it. When the service
  does not get the new one, the mark stays. When it may have, as when only its answer was lost, the
  browser keeps the subscription, so the service never counts one that the browser has dropped, and
  the page asks which it is when it is opened again. A page left and opened again while a phone is
  being turned on waits for the answer, so that a second press makes no second subscription. After a
  test that finds the subscription ended, the page shows the device as off, with the button that
  turns it on.
- **No notification says either,** since it would reach no device, at every look for as long as it
  lasts. The check that sends them takes such a line as one that is well, and still reports a watch
  that stops meanwhile.
- **When a notification goes:** once the watch has found a service marked at two looks at least 30
  minutes apart, as long as any watch waits between looks, so that a deploy or a computer that slept
  sends none; once for each outage, kept in the store under a tag of its own until the service is
  well again; between 9 AM and 9 PM Eastern; several together in one; and none when a service is
  well again. While the disk is full no service can keep its file, so all look stopped, and one
  notification says it.
- **Ctrl+C takes a watch's record out,** as it was stopped on purpose. One that crashed, was killed
  or lost its window leaves it, and is marked: until it runs again, or, when it died in a lineup
  check or a read of closing prices, until one goes well.

### Phase 5: Odds and promotion maximizer

- An odds client for the chosen provider. To stay inside a free quota, odds are fetched on
  demand, when a promotion or a bet list is opened, and then cached. Every price shows its age.
  The client asks only for the markets a promotion needs and names the books it wants,
  because The Odds API charges for each market and each region.
- An odds maths library: price conversion, removing the bookmaker's margin to get a fair
  price, expected value, hedge and arbitrage calculators and Kelly staking. This is pure
  arithmetic and suits the template's strict typing and coverage floor.
- Promotions are entered through a short form with type, terms, limits and expiry.
- For each promotion the optimizer picks the best current market and reports the expected
  value, with an optional hedge at another of the owner's books where one is worked out.

| Promotion | How it is valued | What a push is worth |
|-----------|------------------|----------------------|
| Bonus bet (stake not returned) | Share of face value converted to cash; highest on longer odds, and fixed in advance when hedged at another book, which a BetMGM one is not | 70% of face value: it comes back as a bonus bet |
| Profit boost, or a boosted price on one named bet | Expected value against the fair price, with the largest stake worth using | Nothing: the stake comes back and the boost is used up |
| No-sweat or second-chance bet | Normal expected value plus the refund's value times the chance of losing | Nothing: the stake comes back and the no-sweat is used up |
| Deposit match with playthrough | Bonus amount minus the expected cost of the required wagering | The value is the same: the bet is made again |
| Bet-and-get | Bonus value minus the expected loss on the qualifying bet | Nothing: the stake comes back and no reward is earned |
| Parlay boosts and insurance | Estimated margin on the parlay against the size of the boost; often not worth using | The leg comes out, and the rest are paid with the boost for the legs left, or with no refund |
| Early Win (paid as a win once the team leads by a margin) | Normal expected value at the team's chance of winning plus the fitted chance it leads by the margin and loses; NBA moneylines only | A moneyline has no number to land on |

The last column is counted for the NFL's spreads and totals since 2026-12-31, when the owner
confirmed it: see "What a push is worth" below.

Having accounts at FanDuel and DraftKings is what makes hedging possible. Sportsbooks can
limit accounts that only ever play promotions, so the tool shows the unhedged option as well.
The owner read both books' Pennsylvania terms on 2026-12-10, which the legal rules required before hedge
suggestions were built. Each promotion's own terms still apply to it.

Built so far, on 2026-12-10, in `src/sportstools/odds/`:

- The odds maths: American and decimal prices, a market's margin, fair chances and prices
  with the margin removed, expected value, hedges, arbitrage and Kelly staking. The margin
  is removed either by scaling every implied chance alike or by the power method, which
  takes more of it from the longer prices. Expected value and hedges also cover a bonus
  bet, whose stake is not returned.
- A client for The Odds API behind an `OddsSource` interface, so the provider can be
  swapped. It lists events, reads the featured markets for every game, and reads any
  market, player props included, one game at a time. It names the markets and the books
  in every call and gives the most a call can cost. Answers are cached for ten minutes,
  each market carries the time the book last showed its prices, and the credits the API
  reports are kept between runs. A used-up quota and a rejected key are reported as such
  and never retried.
- The API key is read from `ODDS_API_KEY` in `.env` and sent in the `x-api-key` header,
  which the usage guide documents, so it stays out of URLs, the cache, logs and errors.
- The Odds API's terms, last updated 2026-08-31, were read again and say what "Phase 0
  findings" records: storing and showing the data is allowed, reselling it as a data
  product is not, and the key must be kept private.

The owner has created a key. On 2026-12-11 the tests behind the `integration` marker
passed against the real API: listing events cost nothing, and one market at one book cost
one credit, read from the header the usage guide documents. The error format has still
not been seen from the real API. The free plan does return player props: on 2026-12-11
one game's player points and its alternate lines were read, for two credits, and six of
the ten books answered. Five of them gave the alternate lines, which are one-sided: an
over at each line and no under.

Built on 2026-12-10 in `src/sportstools/promos/`, with `sportstools promos` to show it:

- Promotions are entered in `promos.toml`, which git ignores. A form waited for the web
  app's login, built on 2026-12-19, and followed on 2026-12-20: Phase 4 records it, and it
  writes the same file. `promos.example.toml` shows every kind with made-up offers.
- Each kind in the table above is valued, with parlay boosts and parlay insurance as two
  kinds. The fair chance of a bet is the consensus of up to ten books in one region,
  which costs the same credits as two, with each book's margin removed by the power
  method.
- For each active promotion the optimizer picks the play with the highest expected value
  and, for single bets, the play with the most profit locked in by a hedge at the
  owner's other book.

Left out so far: same-game parlays, which since 2026-12-17 are listed to look up but not
picked ([#52](https://github.com/JustinGOrefice/SportsTools/issues/52)), and player props apart
from the one a boosted price names since 2026-12-11 and those a profit boost names since
2026-12-17 ([#49](https://github.com/JustinGOrefice/SportsTools/issues/49)), both below.
Another sport is read when a promotion names one. A bonus bet won from a promotion counts
at 70% of face value unless the promotion says otherwise, which is an assumption to replace
with the owner's own results
([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)).

The owner ran `promos` against real prices on 2026-12-11, with the example promotions and
not yet the owner's own. The three featured markets cost three credits, as `credit_cost` works
out. The sums were checked on that run: each expected value, parlay price and hedge
follows from the prices and the fair chances printed beside it. No price from it is
recorded here. It showed one fault, fixed the same day, and two things the owner decided
on that day:

- An expiry in a later year printed without its year, so it read as a date a few weeks
  off. A time in another year than the current one now carries its year, in the
  promotions and in the bet log, which runs over more than one year.
- The fair chance behind a play can rest on two or three books, the owner's two among
  them, for a game more than a week away that few books have priced. The smart bets
  need four books, and the promotions take any number and print it. The owner decided to
  keep such a play and warn about it: a leg that fewer than four books price now says
  that its fair chance is a rough estimate. The figure is `TRUSTED_BOOKS` in
  `odds/consensus.py`, and the smart bets' minimum reads the same one.
- A hedge was not held to the bankroll rules, so it could be many times the amount it
  locks in, and neither was a promotion's own stake. The smart bets' stakes are held to
  them. The owner decided to warn and not to cut: with a rules file, a stake or a hedge
  of the owner's own money that is over the rules is marked with the rule that binds,
  whether the maximum stake, the budget or the loss limit, as `bets add` words it. A
  hedge is checked with the first bet counted as placed, when that bet's stake is the
  owner's own money, so two bets that each fit the budget alone are still marked when
  together they do not. A smaller hedge would not lock the profit in, so nothing is cut
  down. A bonus bet's stake
  is not the owner's money and a deposit match's wagering is spread over many bets, so
  neither is held against a rule. A rules file or a bet log that cannot be read now stops
  `promos`, as it stops `smart-bets`.

It was run again on 2026-12-11 with the three decisions built and the owner's bankroll
rules set, still with the example promotions. The year showed on the expiries in 2030. A
leg that two or three books priced carried its warning, and one that seven priced did not.
A stake and a hedge over the rules were each marked with the rule that binds, a bonus
bet's stake and a deposit match were not, and a hedge was held to what the budget left
once the first bet was counted. The read cost three credits again.

The owner's first real promotions were entered on 2026-12-11, from the terms the owner read
in their own accounts: two tokens for a boost on a parlay, one for any fight in boxing or mixed
martial arts on two named days, and one for any soccer match over three. Neither could be
entered as the terms read, so two settings were built that day:

- `kickoff_from` and `kickoff_to` keep a promotion to the games that kick off between
  them. `expires` only says when the bet has to be placed by, and the free list of events
  showed as many fights after the two days as on them, any of which the best parlay could
  have taken a leg from.
- `sport` takes a list, for a promotion that covers more than one. Each sport is read
  apart, at a credit for each market, and a parlay can take its legs from any of them.

Both tokens were then priced against real prices: two sports for the fights and five
leagues for the soccer, one market each, for seven credits. The soccer moneylines have
three sides, the draw among them, and the consensus and the parlay search took them as
they are. Each parlay's price, fair chance and expected value follow from its legs. No
price from that run is recorded here.

The same day's promotions showed what the tool could not value. The owner asked for an
issue for each, and for the first to be built:

- **A boosted price on one named outcome**
  ([#48](https://github.com/JustinGOrefice/SportsTools/issues/48)), built that day and described below.
- **A profit boost on any player prop**
  ([#49](https://github.com/JustinGOrefice/SportsTools/issues/49)), built on 2026-12-17 and described below. It needs a search over a
  slate's props, which costs a credit for each market in each game.
- **A fair chance for a line with one side**
  ([#50](https://github.com/JustinGOrefice/SportsTools/issues/50)), built that day and described below. Books show a player's alternate
  lines with the over alone, so there is no under to take the margin from, and a
  milestone bet is usually on one of them.
- **Futures** ([#51](https://github.com/JustinGOrefice/SportsTools/issues/51)). A profit boost on a futures bet, at both books. Only
  moneylines, spreads and totals are priced.
- **Same-game parlays** ([#52](https://github.com/JustinGOrefice/SportsTools/issues/52)). Every parlay token also covers them. Legs from
  one game move together, so their separate chances cannot price them, and no book's
  price for one is in the data.
- **A reward that is not a bonus bet** ([#53](https://github.com/JustinGOrefice/SportsTools/issues/53)). A bet-and-get that pays in a
  subscription.

The boosted price was built on 2026-12-11 as a kind of promotion, `boosted_price`:

- It is the one kind that does not look for its bet. The promotion names the game, the
  market by The Odds API's key, the side, the line and, for a prop, the player, and gives
  the boosted odds and the most that can be staked.
- Its game is found in the free list of the sport's games and read apart, at a credit for
  each market named. A team's name fits every game it has to play, so the game is the
  first of them, as `bets add --game` takes a team's name, and a kickoff window chooses
  a later one. No other game is read or priced. The promotion had to give the day of its
  game or its own expiry, and a game in play is still its game, so the bet does not pass
  to the team's next game: once its game has kicked off nothing is read, and the report
  says so. Two boosted prices on one game share one read. Since 2027-01-01
  ([#432](https://github.com/JustinGOrefice/SportsTools/issues/432)) the day is needed, as
  the owner chose that day. A finished game leaves the list, so with an expiry alone the bet
  passed to the team's next game once its own was over, until the boost expired. The expiry
  cannot tell the two games apart, as the team can play again before it. A boosted price in
  the file without `kickoff_to` is now not valued and nothing is read for it. The report
  asks for the day, the rest of the file is read as before, and the web app's form does not
  add one without it.
- Part of a name can fit two players at one line, or both teams. Their prices are not
  one bet's, so nothing is valued and the report names the bets the name fits. The other kinds'
  reads of a whole sport are as they were, and a market one of them already brings for
  the sport is not read again for the game: what the one-game read adds is joined to the
  game, so that no book's line is counted twice in the consensus.
- The fair chance is the consensus of the books that price both sides of that line, in
  the market the most of them price in full. The bet is valued at the boosted price and
  the whole stake, and hedged with the other side at the owner's other book when that
  book prices it. The warnings of the other kinds apply: a fair chance from fewer than
  four books, and a stake or a hedge over the bankroll rules.
- It always shows what each book pays for the same bet without the boost, or names a book that
  has it at two prices in one market (see Phase 6). When no book
  prices both sides, it says so and gives the chance at which the boosted price breaks
  even beside the chances those prices imply, with the books' margins still in them.
  That was as far as it went until #50, which follows.
- The web app's Promotions page shows the same lines. It counts the one game's read in
  the cost it shows before prices are read, and until the list of games is kept it
  counts a boosted price as one game. A list of games holds no price, so its age is no
  longer counted in the age of the prices a page shows.

It was run against real prices that day, on two boosted prices for one game's player
points, for two credits. One was on a line a book priced on both sides and was valued,
with the warning that one book is a rough estimate. The other was on an alternate line
with the over alone, and got what the books pay and where it breaks even. A pick of
"over" had matched a team with those letters in its name in a test, so a side has to be
spelled out in full and only a team is named by a part of its name. No price from that
run is recorded here.

The owner's `promos.toml` holds the owner's own promotions since 2026-12-11, and the owner
ran `promos` from it that day: three tokens for a boost on a parlay, in boxing and mixed
martial arts, in five soccer leagues and in the NFL, and a boosted price, for twelve credits.
Each parlay's price, fair chance and expected value followed from its legs. By then no book
priced both sides of the boosted price's line, where two had a few hours before, so it
got no fair chance. That is the case #50 is for.

The fair chance for a line with one side was built on 2026-12-11, in `odds/consensus.py`:

- A book that shows a line with one side counts by an estimate. `one_sided_chance` finds
  the nearest line the book prices in full for the same bet, in the same market or its
  alternate, and takes the same share of the margin out of the one price: with the power
  method the same exponent, which is what the consensus uses.
- A boosted price counts each book once: by its full line when it shows one in any
  market named, or else by the estimate, and not at all when it prices nothing in full
  for the player. `FairChance` says how many of its books were estimates, and the report
  says so with the figure below.
- Two ways were named in the issue. A distribution fitted to a book's ladder of prices
  was not built: the margin had to come out of the ladder first either way, and with
  that done the estimate needs no curve.
- It was checked with the code itself on real prices already kept, at no cost: one
  game's player points, where 21 lines had the over alone at one book and both sides at
  another. One book's estimate missed the other books' fair chance by 2.8 percentage
  points on average and ran 1.0 high. The books' estimates averaged missed by 2.6 and ran
  0.7 high, on 12 lines. Taking nothing out of the price missed by 4.3, all of it high.
  Taking the same proportion out, in place of the same exponent, missed by 2.4, which
  21 lines cannot tell from 2.8, so the consensus's own method was kept. Books that
  price both sides differ from their own consensus by 0.9. So the estimate is some three
  times rougher than a full line and a little kind to the over.
- A book prices its alternate at its main line's number as it prices the main line: the
  same price in 28 of 40 cases, and within a point of chance in the rest.

Left out so far: one game is a small sample, and all but one of the 21 lines were a point
from the book's main line. An estimate further out is less sure than the figure says, and
nothing limited how far out one was made. On 2026-12-17 the owner chose to build a limit
and to spend about 40 credits measuring the estimate again
([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)). Built that day:

- A line whose price's implied chance is more than `MAX_ESTIMATE_GAP` from that of the
  same side of the book's line in full gets no estimate from that book. How far the 21
  lines were in chance was not recorded, so it started at 10 points, a judgment, to be
  set from the check below. When every book that shows the bet is left out this way, the
  report says so in place of saying that no line for the player is priced in full.
- `sportstools check-estimate` reads games that have not kicked off, each for one player
  prop market and its alternate lines, the markets taken in turn, and stops before the
  next read could pass a cap on credits: 40 by default, about 20 games across two
  markets. It sets each estimate against the other books' fair chance for the same line
  and prints the miss in bands of distance (under 5, 5 to 10, 10 to 20 and 20 or more
  points of chance), inside the limit and outside it, by market, beside taking nothing
  out of the price and beside how far books that price a line in full differ from each
  other. It was tested on made-up prices only; the owner runs it against real ones.

The owner ran the check that day: 20 games on two receiving markets, 32 credits, 132
lines. The estimate missed by 2.7 on average and ran 0.8 high, so `TYPICAL_ESTIMATE_MISS`
stays at 2.8. By distance: under 5 points 2.0 (72 lines), 5 to 10 points 6.5 (10 lines),
10 to 20 points 2.1 (31 lines), 20 or more 4.0 (19 lines); taking nothing out of the price
missed by 4.2. So `MAX_ESTIMATE_GAP` went from 10 to 20 points.

Still open on #83: the bonus bet's 70%. Since 2026-12-21 the bets report measures the
owner's own bonus bets (Phase 6), and the owner chose on 2026-12-23 to keep the 70% until
enough of them are in. On 2026-12-28 they settled what enough is, as Phase 6 records. The smart
bets count a prop's line with one side by the same estimate since
[#80](https://github.com/JustinGOrefice/SportsTools/issues/80), as Phase 6 records.

On 2026-12-17 a profit boost could name player prop markets
([#49](https://github.com/JustinGOrefice/SportsTools/issues/49)). `markets` takes any of The
Odds API's keys for a profit boost, as in `markets = ["player_pass_yds",
"player_pass_yds_alternate"]`, beside the moneyline, spread and total. The three main
markets are still read for every game at once; each prop market is read one game at a time,
for each game the promotion covers that has not kicked off, at a credit a market a game.
Every prop the owner's book prices is valued under the boost, with its fair chance taken
across the market and its alternate lines: a book that shows the line in full counts by its
two sides, and one that shows it with one side counts by the estimate from #50, each book
once. The report names the books behind each chance, as the other kinds do, and says in how
many of the games the props were priced. Before reading, `promos --cost` says what the read
would cost, from the free list of games, and `promos` reads no game one at a time past
`--max-credits` (20 by default, a judgment: about one market across most of an NFL slate of
16 games). Both `promos` and the web app say what credits the read used. The web app reads
nothing unasked, so before its first read it gives the cost of each game whose props are
read, and the exact cost once the list of games is kept. Only markets the Pennsylvania
markets list has at the promotion's book are read, and it had no player props then; since
2026-12-21 it has the NFL props the same-game parlays use and some NBA and NHL props, as
below.

On 2026-12-21 a profit boost or a parlay boost could take a game's alternate spreads and
totals ([#187](https://github.com/JustinGOrefice/SportsTools/issues/187)), among the owner's
most frequent boosted bets at both books. `alternate_spreads` and `alternate_totals` go in
`markets`, or are ticked on the web app's Promotions form, and are read as a player prop
is: one game at a time, at a credit a market a game. The owner chose how far a read goes:
`games` names the games where the promotion says, and otherwise every game still to kick
off is read, as long as the reads cost no more than `--max-credits`, which stops the read
and says what it would cost. Two alternate markets on a full NFL slate are about 32
credits, past the 20 allowed by default. Built that day:

- **One line across both markets.** An alternate line's family is the main market's, so
  the over at 47.5 in one book's alternates and in another book's main total are one line,
  and each book counts once, by its full line in either market, or else by the estimate
  from #50. The fair chance of a main line takes in the alternates of the books whose main
  line is elsewhere.
- **The hedge** is looked for among the other book's main and alternate lines, at the
  longest price, so a bet on one book's alternate total can be hedged on the other's main
  total. Where the bet's own book shows the line with one side, the other side is the one
  the other book pairs with it.
- **The report** signs an alternate spread as it signs the main one, and says "alternate
  lines" where the markets read one game at a time are not player props. Sleeper's player
  list is not read for a parlay boost whose only such markets are alternate lines.
- **Parlays.** A parlay across games can take an alternate line as a leg. Same-game
  parlays stay on each game's moneyline, main spread and main total, as they were
  measured, and the report says so where same-game parlays are listed.
- **Pushes.** Alternate lines are where whole numbers are most often offered. A play on a
  whole number, main or alternate, said since that day that it can push: its fair chance is
  the two sides' with the push left out, so its expected value was mostly a little high, and a
  hedged bet that pushes returns both stakes and locks in nothing. Since 2026-12-31 the chance
  of a push is counted before the bets are ranked, for the NFL's spreads and totals, as
  "What a push is worth" below records.
- **Checked on real prices** the same evening, on one NFL game's alternate spreads and
  totals, for 2 credits. Five books answered. FanDuel shows its furthest lines with the
  near-certain side at 1.0, no real price: 8 of its 100 alternate spreads and 7 of its 108
  alternate totals. The client left out any market with one such price whole, so none of
  FanDuel's alternate lines could be used and the boost found nothing. Now only a line with
  a side at no real price is left out, both of its sides, and the rest of the market is
  kept. A market that is one line, such as a moneyline or a futures field, still goes
  whole, since a line is never priced from part of it. On the same answer the boost then
  found a play at FanDuel, valued across four books and hedged at DraftKings.

Since 2026-12-31 a bonus bet and a no-sweat bet can name them too
([#393](https://github.com/JustinGOrefice/SportsTools/issues/393)). Both are worth most at long
odds, and among the main lines only an underdog's moneyline has any. They are read under the
same rule and at the same cost, and a promotion that does not name them reads none. On the
real prices above, a bonus bet was worth 53% of its face value on FanDuel's best line near
even, and 70% on its best of all, a little past +400. The longest prices came out lower, since
the power method takes more of the margin from them. At long odds the figure leans on that
choice: with the margin taken out in proportion instead, the same bet came out at 83%.

The bet log caught up the same day, 2026-12-21. A bet the promotions recommend on an alternate
line had no way to get a closing price: `bets close` read only the three main markets and the
player props, and a bet logged as a main total at an alternate number, over 52.5 when the
main total was 44.5, was compared with the main total and reported an 8-point move. Built
that day:

- **Logged by its own market.** `bets add`, `bets leg` and the web app's forms take
  `alternate_spreads` and `alternate_totals` as markets, on a team with a line, like a
  main spread or total. A main line keeps its own market: only the market tells the tool,
  before kickoff, that a bet needs its game read on its own, so the cost of a read is known
  before it is made, and a main line keeps its cheaper read with every game.
- **Read as a prop is.** An alternate line is read with the props, one game at a time,
  with `bets close --props`, `--watch --props` (the server's `close-watch` already passes
  it) and the Bets page's second button, now **Read all closing prices**. The game's main
  spread or total is read beside it, unless the read of every game has it already.
- **At its own number.** Its close is the book's price at the bet's number, among the
  alternate lines or as the main line if that has moved there, at the longer price if both
  show it, and its fair chance is the family consensus the promotions use. No other number
  stands in, as it does for a main line or a prop whose line moved: alternate lines step
  from one number to the next, so a nearby one is another bet.

A prop on a player's alternate line, such as `player_pass_yds_alternate`, still closed as a
main prop does, and mostly with no fair chance: books show those lines with the over alone,
and only a book with both sides counted. So the bet was left out of the average edge at the
close, and a bonus bet on one had no worth there to count toward the 20 that
[#83](https://github.com/JustinGOrefice/SportsTools/issues/83) needs
([#361](https://github.com/JustinGOrefice/SportsTools/issues/361)). Since 2026-12-28:

- **The same consensus.** Its fair chance is the family consensus too, the one the
  promotions and the smart bets value the line with. A book that shows one side counts by
  the estimate from the nearest line it prices in full, within the same limit
  (`MAX_ESTIMATE_GAP`). The log does not keep how many books were estimates, so no bet's
  own line says it: a note under the bet report does.
- **Its main market is read beside it**, since that is where the margin comes from: one more
  credit at most for each such market on a game, unless a bet on the main market has it read
  anyway. What `bets close`, the watch and the Bets page say a read could cost counts it.
- **At its own number**, among the alternate lines or as the main line, and at no other:
  Claude's choice, for the reason above. With the main market read as well, the nearest
  number could have been the main line, which is another bet.
- A prop on a main market closes as before, at the nearest line when its own has gone and
  against the books that price both sides. A leg of a parlay closes as a single bet does.

When the owner updated `promos.toml` on 2026-12-12, the boosted price from the day before
was still in it: its game had been played, but it had no `expires`, only the day of its
game, so it still counted as active and a read would have spent credits on a game that was
over. The owner asked for promotions whose time has passed to be taken out of the file
without being asked. Built that day:

- A promotion is over once its `expires` has passed, or once its `kickoff_to` has, since
  none of its games is left to bet on after that.
- `promos`, `promos --list` and the web app's Promotions page take each promotion that is
  over out of the file as they read it, with the comment lines just above it, and name
  what they took out. Every other line stays as it was typed. Since 2027-01-01 opening the
  Promotions page changes nothing in the file, as with every other page: it leaves out the
  promotions that are over and names them. They are taken out once the page's prices are
  read, or when a promotion is added there or removed.
- The file is cut at its `[[promotion]]` lines, and written only when what is left reads
  as exactly the promotions that should be left. It is written beside the file and
  renamed over it, so it is never left half written, and it keeps its permissions. A
  file whose promotions are not each a `[[promotion]]` table, or that cannot be written,
  is left as it is, and a promotion that is over is left out of the report as before.

The same day's promotions held one more kind the tool cannot value, and the owner asked for
an issue for it: **a parlay boost that grows with each leg**
([#98](https://github.com/JustinGOrefice/SportsTools/issues/98)), from 5% on two legs up
to a cap. A `parlay_boost` takes one boost for one number of legs, so it cannot weigh a
bigger boost against a longer parlay. The others that day were futures
([#51](https://github.com/JustinGOrefice/SportsTools/issues/51)), same-game parlays
([#52](https://github.com/JustinGOrefice/SportsTools/issues/52)) and a bet-and-get paid in
a subscription ([#53](https://github.com/JustinGOrefice/SportsTools/issues/53)), which
have issues already.

Asked on 2026-12-17 whether recommending only FanDuel and DraftKings was enough to keep to
Pennsylvania's markets ([#7](https://github.com/JustinGOrefice/SportsTools/issues/7)),
the owner chose to keep a list. Built that day:

- `pa-markets.toml`, in the repository, lists by book and sport the markets the owner has
  seen offered in Pennsylvania. `promos`, `smart-bets` and the web app recommend a bet or
  a hedge only in a market on it, read no other market, and name the markets they left
  out. The consensus fair chance still uses every book.
- The list starts with the NFL's moneyline, spread and total at both books. Pennsylvania's
  rules let the Gaming Control Board approve point spread, money line and total wagers on
  professional games (58 Pa. Code § 1401a.6), and its list of sportsbooks shows FanDuel
  and DraftKings online in the state since 2019. Neither book's own list of Pennsylvania
  wagers is public, so the owner confirms each market in the book's app. Player props and
  other sports wait until the owner has seen them offered there.
- On 2026-12-21 the list gained college football's moneyline, spread and total at both
  books and FanDuel's college football championship futures, which the owner saw in the
  apps on 2026-12-17. The owner then asked for every market the books offer to be
  covered, so the list also gained, at both books, the game lines of the NBA, college
  basketball, the NHL, the Premier League and La Liga, and the winner of a boxing or MMA
  fight; alternate spreads and totals and the title futures of the NFL, college football,
  the NBA and college basketball; the NFL props the same-game parlays use, the NBA's
  points, rebounds, assists, threes and points-rebounds-assists props, and the NHL's
  anytime goalscorer. Each entry's note says which of them were already confirmed in the
  apps and which are listed on that instruction alone, not yet confirmed. The file's
  header and `odds/pa_markets.py` say the same: a market may be listed before it is
  confirmed, and comes out if the app does not offer it.

The parlay boost that grows with each leg
([#98](https://github.com/JustinGOrefice/SportsTools/issues/98)) was built on 2026-12-17:

- A `parlay_boost` takes `boost_by_legs`, such as `{ 2 = 5, 3 = 10, 4 = 20 }`, in place of
  `boost` and `legs`, as the promotion's terms list it. The largest number of legs given
  counts for any parlay longer than it. A promotion that gives both, or neither, is
  refused.
- The parlay search runs once for each number of legs the schedule gives, with that
  number's boost, and recommends the parlay with the highest expected value. The report
  says how many legs to take, the boost they earn and what each number of legs was worth.
  A parlay longer than the schedule's largest number is not tried: it earns no more boost.
  Every leg comes from a sport already read, so it costs no more credits.
- `promos --list` and the web app's Promotions page show the schedule, and
  `promos.example.toml` has an example. It was tested on made-up prices only.

A bet-and-get whose reward is not a bonus bet
([#53](https://github.com/JustinGOrefice/SportsTools/issues/53)) was built on 2026-12-17:

- A `bet_and_get` takes `reward`, what the reward is, and `reward_value`, what it is worth
  to the owner in dollars, in place of `bonus`. The figure is the owner's to set and is
  counted whole, not at the 70% a bonus bet is: a reward the owner would not have bought is
  worth less to them than its price, so the tool never guesses it. A promotion that gives both,
  or a `reward` without its value, is refused, and so is `bonus_bet_value` beside a reward.
- The report and `promos --list` name the reward, say that it is not a bonus bet, and say
  that its figure is the owner's own value for it, beside the expected value. Under a
  hedge, they say how much of what it locks in is the reward and not cash.
- `over_several_bets = true` lets the qualifying amount be wagered over more than one bet,
  when the terms count wagering and not a single bet. It is valued as bets priced like the
  one shown and, like a deposit match's wagering, is not held to the bankroll rules as one
  stake. It cannot be given with `requires_win`, which is for one bet.
- `promos.example.toml` has an example. It was tested on made-up prices only.

Futures ([#51](https://github.com/JustinGOrefice/SportsTools/issues/51)) were built on
2026-12-17:

- **The data.** The Odds API lists each competition with futures, such as
  `americanfootball_nfl_super_bowl_winner` or a golf major, as a sport of its own, with one
  event and one market, `outrights`
  ([outrights release notes](https://the-odds-api.com/releases/outrights.html),
  [v4 guide](https://the-odds-api.com/liveapi/guides/v4/),
  [betting markets](https://the-odds-api.com/sports-odds-data/betting-markets.html)).
  The free list of sports marks the ones with futures (`has_outrights`), and reading one
  costs a credit for up to ten books in a region, like any other market. The event's start
  is the start of what decides it, and it has no home or away team. The documentation shows
  the market in the US region but does not say whether FanDuel prices it; its World Series
  page shows DraftKings. So `sportstools futures` lists the competitions for free, and
  `sportstools futures KEY` reads one, for a credit, and says which books price its whole
  field. The owner runs it before relying on a competition.
- **A promotion for futures** names the competition as its `sport` and gives
  `markets = ["outrights"]`, which is how it names the market it is for. A part of a
  competition, such as a conference title, can be named only where The Odds API lists it
  as a competition of its own, and the list from `sportstools futures` shows which it
  does. `games` takes parts of the outcomes' names. Only a profit boost, a bonus bet and a
  no-sweat bet take futures; the other kinds, a kickoff window and futures mixed with other
  markets are refused.
- **The fair chance** is the consensus of the books that price the whole field, the
  outcomes that more than half of the books pricing the competition price. A book that
  leaves part of it out is not counted, since its margin cannot be taken out of a cut-down
  list. The margin is taken out with the power method, as everywhere else, which puts more
  of it on the longer prices; nothing was fitted to choose it for futures, since no record
  of settled futures prices is in the data. The choice moves a long price's chance more
  than anything else, so the report also gives the chance and the expected value with the
  same share taken from every price.
- **No hedge** is worked out, and the report says why: no one bet at the other book covers
  every way a futures bet loses.
- **Settling.** The report says the bet settles once the competition is decided, no sooner
  than its event's start, and that until then the stake is held back under the bankroll
  rules, or the bonus bet's winnings wait.
- A competition is read only once `pa-markets.toml` has `outrights` for it at the
  promotion's book. The list had none then. Since 2026-12-21 it has the title futures of
  the NFL, college football, the NBA and college basketball, some listed before they are
  confirmed in the apps (above).
- It was tested on made-up prices only.

Same-game parlays ([#52](https://github.com/JustinGOrefice/SportsTools/issues/52)) were
looked into on 2026-12-17, from each provider's own documentation:

- **The Odds API gives no price for a combination.** Its v4 guide lists the endpoints for
  sports, events, odds, an event's markets, participants and scores, and historical
  versions of the odds, events and markets, and every market it names is one outcome's
  price. Its list of betting markets
  does not mention parlays. A book sets its own price for a same-game parlay, so without
  that price there is nothing to set a fair chance against, and the tool keeps pricing a
  parlay with one leg from each of its games.
- **Three other providers document a book's own price for one.** OddsPapi's same-game
  parlay endpoint returns the bookmaker's price for a set of legs from one game and names
  FanDuel in its examples, but not DraftKings, and its pricing page does not say which
  plan includes it. OpticOdds' parlay pricer lists DraftKings among its books and not
  FanDuel, and Phase 0 found no usable free tier there. OddsBlaze's same-game parlay
  endpoint takes the book in its address and lists no books. SportsGameOdds, the backup
  provider, says on its parlay page that it does not return a same-game parlay price,
  because the books price the correlation themselves.
- **Those prices come from the book.** OddsPapi's guide says a same-game parlay call can
  "round-trip the bookmaker", and that a book left out of the answer is one whose "own
  pricing service could not resolve the parlay". Whether reading a book's price that way,
  through a provider, keeps to the rule against automated access to a sportsbook is the
  owner's to judge, after reading that provider's terms. Each would also be a new key, on
  a plan the owner would have to choose.
- **A fair chance would need more than the price.** It needs how far two outcomes of one
  game move together, for the pairs that are offered most. The backtest measures it for
  two players' fantasy scores in one game, which is a start for player props.

The owner then asked for the tool to find three same-game parlays from the single prices
it already reads, for the owner to look up in the app and type back the price offered.
That was built the same day:

- **A game's side and its total were measured as unlinked.** On nflverse's schedules for
  1999 to 2025, every finished game with a spread line and a total line, the correlation
  between the favourite covering and the over, each counted as won or lost, is 0.004 ±
  0.012 over 6,947 games, and between the favourite winning and the over 0.006 ± 0.012
  over 7,125 games. Both won 24.21% of the time where unlinked chances give 24.11%, and
  33.07% where they give 32.92%. No band of spreads (3.5 points or less, 3.5 to 7, more
  than 7) or third of the seasons differs from 0 by more than about one and a quarter
  standard errors. The margins themselves are linked a little, 0.051 ± 0.012, but that
  does not carry through to whether each side wins. So the NFL's link in
  `SIDE_TOTAL_LINKS` is 0, and a pair's fair chance is its legs' chances multiplied.
  `scripts/same_game_link.py` measures it again.
- **What is listed.** For a parlay boost that gives a boost on two legs, the best pair of a
  side (moneyline or spread) with the total from each NFL game, ranked by expected value
  at the price the legs multiply to, up to three games. Each shows its fair chance and the
  shortest price worth taking with the boost, rounded toward the longer side and never
  shorter than the promotion's shortest price. The price the book offers is its own and
  usually shorter than the legs multiplied, so a pair whose legs multiply to less than the
  promotion's shortest price is left out, and one that multiplies past its longest is
  kept and ranked at that longest price. A leg under the promotion's shortest leg, and a
  pair that would need a price past its longest to be worth taking, are left out too.
- **The check.** `promos --promotion NAME --same-game N --price ODDS` says what the price
  offered is worth with the boost and whether it is inside the odds limits. When it is
  worth taking, it prints the `bets add` command that logs it as a parlay.
- **Left out.** Two sides of one game, such as a moneyline with its spread, move almost as
  one and were not measured. Parlays of three legs or more from one game (up to five legs
  added below), other sports, props (added below) and parlay insurance are not listed.
- **The check in the web app** ([#129](https://github.com/JustinGOrefice/SportsTools/issues/129)).
  The Promotions page has a box under each pair listed for the price the app offers, and
  `GET /api/promos/same-game` answers with the check's own lines and, when the price is
  worth taking, the `bets add` command that logs it. It checks against the prices the page
  shows and reads none, so it spends no credits and needs no cap of its own, and it says
  to read prices first when there are none to check against. It refuses a pair that is no
  longer the one the page named, since a new read can list other pairs under the same
  numbers. Since 2027-01-01 it refuses one on other games than the page had too, since two
  teams that meet twice can give two pairs one name
  ([#466](https://github.com/JustinGOrefice/SportsTools/issues/466)).
  **Log this bet**, under a price worth taking, adds the bet to the log with
  `POST /api/promos/same-game/log`: the bet the command logs, with its legs matched to
  the game as well, so the log knows they are on one game and that it gets no closing
  price, and nothing waits for `bets leg`. It checks the price again and logs only a price
  worth taking. Since 2026-12-23 it opens the same form as a promotion's play, so the odds
  and the stake are the owner's to change. The bet is noted with its promotion's name, so
  the page knows it is in the log and does not log it twice. One logged with the command is
  known by its words and the day of its game, since its legs are not matched yet. One logged
  by a version of the tool from before this has another note, and is not known.
- **The check and the bankroll rules** ([#362](https://github.com/JustinGOrefice/SportsTools/issues/362)).
  Until 2026-12-28 the check gave a stake and never said when it was over the rules, though
  the report's other bets had been marked since 2026-12-11: the warning came only once the
  bet was logged. Now the check, of an SGP+ too, has the same line under its stake, on the
  command line and in the web app, with the rule that binds. The stake is not cut down, as
  the owner decided for the others, and the bet can still be logged. "Worth taking at this
  price." stays below the mark, which was Claude's choice: it is said of the price, as the
  list says it of each parlay, and the report leaves the value of a marked bet as it is.

A moneyline with a spread from one game
([#128](https://github.com/JustinGOrefice/SportsTools/issues/128)) was added on 2026-12-17:

- **The margin settles both, so nothing is fitted.** For one team, covering a spread it
  gives means it has won, and winning means it has covered a spread it gets, so both win
  at the less likely leg's chance. A favourite's moneyline with the underdog's spread wins
  only when the favourite wins by less than the points, and one of the two always wins, so
  both win at the two chances added less 1. The underdog's moneyline with the favourite's
  spread never wins. Each follows from the two legs' own fair chances, with no link to
  measure.
- **Checked on past games.** `scripts/same_game_sides.py` reads nflverse's schedules for
  every finished game from 2006, the first season with all four prices, to 2025 with a
  half-point spread and prices for both sides of both markets, 2,402 games, with the
  margin removed by the power method as the tool does. How often both won, against the
  chance from the margin and the chances multiplied:

  | Pairing | Both won | From the margin | Multiplied |
  | --- | --- | --- | --- |
  | Favourite's moneyline + its spread | 48.5% ± 1.0 | 49.9% | 34.1% |
  | Underdog's moneyline + its spread | 32.6% ± 1.0 | 31.5% | 15.8% |
  | Favourite's moneyline + underdog's spread | 19.0% ± 0.8 | 18.6% | 34.4% |
  | Underdog's moneyline + favourite's spread | 0% | 0% | 15.7% |

  By band of spreads (3.5 points or less, 3.5 to 7, more than 7) and by third of the
  seasons, the favourite's moneyline with the underdog's spread is within about one
  standard error every time, and 2020 to 2025 is within about one for all three. Of the
  other 12 figures, one is past two standard errors, underdogs in 2006 to 2012 at 2.3,
  about what 21 figures give by chance. What gap there is comes from the single legs' own
  chances, such as favourites covering a little under half the time, which every bet the
  tool prices shares, not from how the two legs go together. The sample does not support
  a correction, so none is made. Multiplying the chances would claim 34% where 19%
  happened, or half of what happened for an underdog, which is why #122 left these out.
- **What is listed.** A team's moneyline with a half-point spread from the same NFL game,
  either team's, beside the side and total pairs, the best pair of either kind from each
  game. A spread on a whole number is left out, since a push on it changes what the
  parlay pays. A tie, rare in the NFL and settled on a moneyline by each book's own rules,
  is left out of the chance. A book prices linked legs as one, far from what they multiply
  to, so the pairs are ranked, and held to the promotion's shortest price, at a likely
  price: the fair price for the pair cut by what each leg's price keeps for the book. For
  a side with the total that is the legs multiplied, as before. The report shows it for a moneyline
  with a spread, and says to try the next pair if the app will not combine the two.
- **Left out.** Other sports, where ties, pushes and run or puck lines need their own look.

Three legs from one game ([#127](https://github.com/JustinGOrefice/SportsTools/issues/127))
were added the same day. From the markets the tool reads, three legs are a game's
moneyline, a half-point spread and its total, so that is what is listed:

- **The moneyline and the spread are counted as #128 counts them.** Together they win
  where both lines are cleared, so every three-leg parlay that can win is one of six
  cells: three regions of the margin (the underdog wins, the favourite wins without
  covering, the favourite covers) by two sides of the total.
- **The margin and the total are linked by a Gaussian copula.** The total's chance and the
  margin region's chance are put on the normal scale and joined with a correlation, the
  link `SIDE_TOTAL_LINKS` holds for the game's sport and band of the spread, and the
  copula keeps the answer a valid probability for any legs and any link
  (`promos/copula.py`, Genz's method for two linked normals). At 0 the chances multiply,
  so the side and total pairs are counted as before.
- **The link was fitted on held-out seasons and stays 0.** `scripts/same_game_three_legs.py`
  reads nflverse's schedules for 2006 to 2025 and keeps the 2,375 games with a half-point
  spread, prices for both sides of all three markets, no tie and no push on the total,
  with the margin removed by the power method as the tool does. Fitted on 2006 to 2015
  (968 games), the link is -0.009 ± 0.046. On 2016 to 2025 (1,407 games, not seen in the
  fit), it does no better than 0 (the log-likelihood moves by -0.01), and with 0 each of
  the six cells is within 0.9 standard errors of what happened. From the games alone, the
  correlation of each region with the over is +0.006 ± 0.021 for the underdog winning,
  -0.007 ± 0.021 for the favourite winning without covering and 0.000 ± 0.021 for it
  covering, and no band of spreads moves any of them past 1.7 standard errors. The narrow
  win, which three legs add, came in 447 times where the books' chances gave 442.
- **What is listed.** For a parlay boost that gives a boost on three legs, the best
  moneyline, half-point spread and total from each NFL game, up to three games, after the
  two-leg pairs when it boosts both. Like a moneyline with a spread, they are ranked, and
  held to the promotion's shortest and longest prices, at the likely price, which the
  report shows. The check uses the boost for three legs, and the log command logs three
  legs.
- **Left out.** Four legs or more from one game (up to five legs added below) need markets
  the tool does not read, such as props ([#126](https://github.com/JustinGOrefice/SportsTools/issues/126))
  or alternate lines.

Player props were added to the two-leg list the same day too
([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)):

- **What a prop's link rests on.** nflverse keeps player stats (CC BY 4.0) but no prop
  lines, so `scripts/prop_link.py` gives each player-game the line a book would most likely
  set: the median of the player's other games that season for yards, the half point under
  their average rounded up for counts such as receptions, and for an anytime touchdown
  whether they scored. Only regulars are counted: at least five other games that season,
  and a line at or above a floor (150 passing yards, 30 rushing, 25 receiving, 2
  receptions and so on). For each prop and each of the game's over, the player's team
  covering and the team winning, it finds the latent correlation: that of two normal
  variables, each cut at its leg's chance, that gives how often both won. Unlike a
  correlation of wins and losses, it carries over from one line to another, so an
  alternate line far from the middle is linked by less. The error comes from resampling
  whole games. On 2006 to 2025, over 5,375 to 5,431 games:

  | Prop | Player-games | With the over | With covering | With winning |
  | --- | --- | --- | --- | --- |
  | Passing yards | 10,047 | +0.336 ± 0.015 | +0.027 ± 0.015 | +0.019 ± 0.015 |
  | Pass attempts | 10,363 | +0.093 ± 0.016 | -0.307 ± 0.015 | -0.324 ± 0.015 |
  | Completions | 10,314 | +0.172 ± 0.014 | -0.127 ± 0.016 | -0.136 ± 0.017 |
  | Passing touchdowns | 11,061 | +0.468 ± 0.011 | +0.263 ± 0.013 | +0.214 ± 0.013 |
  | Rushing yards | 12,297 | +0.060 ± 0.014 | +0.323 ± 0.014 | +0.329 ± 0.014 |
  | Rushing attempts | 13,303 | -0.006 ± 0.012 | +0.406 ± 0.012 | +0.421 ± 0.013 |
  | Receiving yards | 34,052 | +0.154 ± 0.008 | +0.022 ± 0.008 | +0.027 ± 0.008 |
  | Receptions | 49,330 | +0.096 ± 0.007 | -0.060 ± 0.007 | -0.053 ± 0.008 |
  | Anytime touchdown | 44,189 | +0.253 ± 0.006 | +0.201 ± 0.007 | +0.222 ± 0.006 |

  Passing props are a quarterback's; rushing props a running back's; receiving props and
  the anytime touchdown a wide receiver's, tight end's or running back's.
- **Held out.** Fitted on 2006 to 2017 and checked on 2018 to 2025, the fitted link was
  nearer how often both won than unlinked chances were in 26 of the 27 cells. Passing
  yards with the over, for one: both won 29.71% ± 0.72% of the 4,043 held-out times, the
  fitted link says 29.07% and unlinked chances 23.87%. The one miss is rushing attempts
  with the over, which is no link either way.
- **What is used.** `PROP_LINKS` in `src/sportstools/promos/same_game.py` keeps the
  whole-sample figure where it is more than two standard errors from zero and the held-out
  seasons agree, and 0 elsewhere: passing yards with covering or winning, and rushing
  attempts with the over. A pair's fair chance is the bivariate normal chance of both,
  from the two legs' fair chances and that link.
- **What it does not show.** A proxy line is not the book's line, and a player's own
  season median carries noise a book's line would not, which tends to make a link look
  smaller than it is. So the figures are more likely too small than too large, which for
  the positive links means the fair chance is, if anything, cautious. They are for the
  regulars a book posts lines for, and other sports were not measured. They also ran while
  nflverse's schedules named the Rams STL to 2015, the Chargers SD to 2016 and the Raiders
  OAK to 2019, so those teams' players counted as the visitors in their own home games, as
  they did in `scripts/prop_parlay_check.py`'s checks below; `scripts/narrow_win_prop.py`'s
  check below counted them as the underdog's whenever their team was favoured. "Teams that
  have moved", in Phase 7, says what that moves.
- **What is listed.** A parlay boost on two legs whose `markets` name player props pairs
  each measured prop with its game's total and with each side (moneyline or spread),
  beside the pairs above, and lists the best pair from each game. A prop needs its
  player's team and position, from Sleeper's player list, and is paired only when the
  player is found on just one of the game's two teams at a measured position. A book
  prices the link too, so where it makes a pair likelier the pair is ranked, held to the
  promotion's shortest price and shown at a likely price, as a moneyline with a spread
  is: the legs multiplied and divided by how much likelier the link makes them. A
  measured link that makes a pair less likely is not counted on to lengthen a book's
  price, since it is an estimate. The report names any prop market that was
  not measured, and says when Sleeper's player list could not be read; a player who is not
  found, or is at a position that was not measured, is left out quietly. Since 2027-01-02 a
  father and a son in one game are each found by the suffix in their names, and where one book
  prices both, the one Sleeper does not list is not found.
- **Left out.** Two props from one game, whose links with each other were not measured
  (added below); a quarterback's rushing props and other positions' props; and props in
  parlays of three legs or more (both added below, the parlays up to five legs).

Two props from one game were added next
([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)):

- **What it rests on.** `scripts/prop_pair_link.py` gives each player-game the same proxy
  line as `scripts/prop_link.py`, for the same regulars, on nflverse's player stats for
  2006 to 2025 (5,431 games). It pairs every two counted props of a game three ways: one
  player's two markets, two teammates' and two opponents'. For each pair of markets and
  each way, it finds the latent correlation of their overs, as for a prop with its game,
  with errors from resampling whole games. A cell with fewer than 2,000 pairs is not
  measured, which leaves 94 cells. Some of them:

  | Props | How the players stand | Pairs | Latent link |
  | --- | --- | --- | --- |
  | Pass attempts and completions | Same player | 10,270 | +0.865 ± 0.006 |
  | Receptions and receiving yards | Same player | 33,367 | +0.810 ± 0.004 |
  | Rushing yards and attempts | Same player | 11,756 | +0.784 ± 0.007 |
  | Passing yards and touchdowns | Same player | 10,047 | +0.471 ± 0.014 |
  | Rushing yards and an anytime touchdown | Same player | 10,769 | +0.418 ± 0.014 |
  | Passing yards and receiving yards | Teammates | 31,981 | +0.387 ± 0.008 |
  | Passing touchdowns and an anytime touchdown | Teammates | 45,262 | +0.283 ± 0.007 |
  | Pass attempts and rushing yards | Teammates | 11,769 | -0.217 ± 0.014 |
  | Two receivers' receiving yards | Teammates | 42,347 | -0.011 ± 0.008 |
  | Two passers' passing yards | Opponents | 4,640 | +0.093 ± 0.028 |
  | Two passers' touchdowns | Opponents | 5,633 | +0.117 ± 0.022 |
  | Two backs' rushing attempts | Opponents | 8,178 | -0.253 ± 0.016 |

- **Held out.** Fitted on 2006 to 2017 and checked on 2018 to 2025, the fitted link was
  nearer how often both won than unlinked chances were in 78 of the 94 cells. A
  quarterback's passing yards with a teammate's receiving yards, for one: both won
  29.13% ± 0.40% of the 12,797 held-out times, the fitted link says 29.14% and unlinked
  chances 22.84%.
- **What is used.** `PROP_PAIR_LINKS` in `src/sportstools/promos/same_game.py` keeps the
  whole-sample figure for the 70 cells where it is more than two standard errors from
  zero and the held-out seasons agree, and 0 for the other 24: 74 were that far from
  zero, and the held-out seasons agreed better with no link for 4 of them. A cell that
  was not measured, such as a running back's rushing and receiving yards, is not paired,
  and neither are two lines of one player's market.
- **What it does not show.** The proxy line's noise is the same as for a prop with its
  game, so the links are more likely too small than too large. For one player's two
  markets built on the same plays, such as receptions and receiving yards, a book's
  price will show a strong link, and books may refuse some of these pairs outright.
- **What is listed.** Beside the pairs above, a parlay boost on two legs pairs every two
  of a game's measured props whose players are placed, and lists the best pair from
  each game, ranked as a prop with its game is. A link that makes a pair less likely is
  not counted on to lengthen a book's price.
- **Left out.** Props in parlays of three legs or more (up to five legs added below), and
  pairs that were not measured.

Parlay rules ([#139](https://github.com/JustinGOrefice/SportsTools/issues/139)) were built
on 2026-12-17, after the owner entered promotions whose terms the file could not state:

- A parlay kind's `min_odds` and `max_odds` were already held to the whole parlay's price,
  as "total bet odds +300 or longer" asks; `promos.example.toml`, the
  [Betting guide](wiki/Betting.md) and the listed limits now say so.
- `min_legs` on a `parlay_boost` is "that many legs or more" at one boost, in place of
  `legs`. The search runs at that number and the next two, since each leg added gives
  more away to the book, and the report says what each was worth.
- `parlays = true` on a `profit_boost` is a boost for "a single, parlay or same-game
  parlay". The best single, with its hedge, is weighed against the best parlay of 2 to 4
  legs at the same boost and limits, and the same-game parlays are listed to look up.
- `parlay_type` on either, `"any"`, `"same_game"` or `"across_games"`, says which parlays
  the boost takes. A same-game boost recommends no parlay across games and says why; one
  across games lists no same-game parlays. Same-game parlays of four legs or more are
  still not listed (up to five legs added below). It was tested on made-up prices only.

A quarterback's rushing props, and props in parlays of three and four legs, were added on
2026-12-18 ([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)):

- **A quarterback's rushing.** `scripts/prop_link.py` now measures a quarterback's rushing
  yards, rushing attempts and anytime touchdown apart from a running back's, with lower
  floors (15 yards, 3 attempts, a touchdown in a fifth of their other games), since a book
  posts these for quarterbacks who run. On 2006 to 2025, as for the other props:

  | Quarterback's prop | Player-games | With the over | With covering | With winning |
  | --- | --- | --- | --- | --- |
  | Rushing yards | 2,744 | +0.066 ± 0.030 | -0.007 ± 0.031 | +0.008 ± 0.032 |
  | Rushing attempts | 4,365 | +0.032 ± 0.025 | +0.186 ± 0.023 | +0.259 ± 0.023 |
  | Anytime touchdown | 2,470 | +0.207 ± 0.035 | +0.144 ± 0.037 | +0.173 ± 0.036 |

  Held out from 2018, the fitted link was nearer how often both won than unlinked chances
  in 7 of the 9 cells; the two misses are rushing yards with covering and with winning,
  which are no link either way. `PROP_LINKS` keeps the 6 that are more than two standard
  errors from zero and agree held out, and 0 for rushing yards with covering and winning
  and rushing attempts with the over. They are kept under `qb:` and the market, so a
  quarterback's rushing props take their own links and a running back's keep theirs.
- **With other props.** `scripts/prop_pair_link.py`, which measures every market
  `scripts/prop_link.py` does, now finds 149 cells with 2,000 pairs or more, 55 of them
  with a quarterback's rushing. The other 94 are unchanged. Of the 55, the fitted link was
  nearer held out in 32, and 15 are more than two standard errors from zero and agree held
  out, which `PROP_PAIR_LINKS` keeps; it keeps 0 for the other 40. The strongest are one
  quarterback's rushing yards and attempts (+0.689 ± 0.018), a back's rushing attempts with
  the other team's quarterback's (-0.174 ± 0.021) and with their own team's (+0.142 ±
  0.020), one quarterback's passing touchdowns with their anytime touchdown (-0.150 ±
  0.033), and their pass attempts with their rushing yards (+0.137 ± 0.031).
- **Three and four legs.** A parlay of a game's props, with one side and one total at
  most, takes every pair's measured link at once: `copula.below_all` gives the chance
  that several linked normal variables are each below their leg's point, integrating one
  out at a time on 16 Gauss-Legendre points, within 0.3% of a 60-point integral on
  made-up cases with links up to 0.9. Links measured a pair at a time need not fit
  together, so a set that cannot is left out. Each pair being right does not make the
  whole right, so `scripts/prop_parlay_check.py` fits every link on 2006 to 2017 alone and
  draws parlays from each game of 2018 to 2025 (2,227 games), each leg on a side picked at
  random, each leg's chance its market's rate in the fitted seasons. On log loss the
  copula beat the chances multiplied for three legs (0.3647 against 0.3672, 87,379
  parlays) and four (0.2240 against 0.2261, 85,921). Split by how far the copula moved
  the chance from the chances multiplied, how often the parlays won moved with it:

  | Copula against multiplied | Three legs: won, copula | Four legs: won, copula |
  | --- | --- | --- |
  | Under 0.8 | 0.674 ± 0.024, 0.648 | 0.637 ± 0.023, 0.620 |
  | 0.8 to 0.95 | 0.862 ± 0.019, 0.887 | 0.871 ± 0.030, 0.884 |
  | 0.95 to 1.05 | 1.015 ± 0.013, 0.999 | 0.983 ± 0.025, 0.999 |
  | 1.05 to 1.25 | 1.090 ± 0.020, 1.126 | 1.118 ± 0.031, 1.131 |
  | Over 1.25 | 1.430 ± 0.043, 1.442 | 1.445 ± 0.041, 1.480 |

  Each figure is a share of the chances multiplied, and the errors come from resampling
  whole games. The copula is within two errors of what happened in every band.
- **What is listed.** For a parlay boost on three or four legs, or on a number of legs or
  more, the best three- and four-leg parlay with a prop from each game, beside the
  others, as many sizes as the boost counts for. Every pair is tried for two legs, but
  three and four are grown from the 10 best of a leg fewer, with legs from the 12 of the
  game that return the most on average, so they are the best the search found and not a
  proof. A full slate of 16 games with three prop markets takes about a second. They are
  ranked and held to the promotion's limits as a pair is.
- **Left out.** Five legs or more. Drawn the same way, 10,475 five-leg parlays had errors
  of 0.08 to 0.14 in each band, too wide to say whether the copula holds there, and each
  takes about sixteen times as long as four legs to work out. A moneyline with a spread
  beside a prop is left out too, since the two are linked by the margin and the prop's
  links were measured with each alone. A link that makes the legs less likely is still
  not counted on to lengthen a book's price.

Five legs were added on 2026-12-21
([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)):

- **A wider check.** `scripts/prop_parlay_check.py --folds 5 --five-draws 40` holds out
  each run of four seasons in turn, with every link fitted on the other sixteen, so all
  5,431 games of 2006 to 2025 are held out once, and draws 40 five-leg parlays from each
  game where it drew 5. It also gives the log loss's gap an error, from resampling games.
  The bar was set before it ran: a log loss lower than the chances multiplied by more
  than two errors, every band within two errors of how often the parlays won, and no
  band's error past 0.06. Five legs cleared it. Over 211,644 parlays the log loss was
  0.13337 against 0.13540, lower by 0.00203 ± 0.00015, and by band:

  | Copula against multiplied | Parlays | Won | Copula |
  | --- | --- | --- | --- |
  | Under 0.8 | 59,022 | 0.591 ± 0.020 | 0.586 |
  | 0.8 to 0.95 | 36,929 | 0.877 ± 0.028 | 0.880 |
  | 0.95 to 1.05 | 33,359 | 0.993 ± 0.030 | 0.998 |
  | 1.05 to 1.25 | 38,517 | 1.167 ± 0.028 | 1.136 |
  | Over 1.25 | 43,817 | 1.498 ± 0.034 | 1.549 |

  As before, each figure is a share of the chances multiplied. Run without the new
  options, the script gives the figures above for three and four legs again, unchanged.
- **Three and four legs, checked the same way.** Four legs are within about one error in
  every band, and the copula's log loss is lower for both sizes by more than fifteen
  errors. Three legs miss by more in the two outer bands: where the copula cuts the
  chance most, 0.684 ± 0.015 of the chances multiplied won against the copula's 0.643,
  and where it raises it most, 1.504 ± 0.025 against 1.445. Both put the copula's chance
  under what happened, so those parlays are, if anything, valued too low. Nothing was
  changed for them.
- **Working it out faster.** One five-leg chance takes about 40 ms in full.
  `copula.below_all(..., rough=True)` integrates on 4 points for each number in place of
  16: about forty times as fast, and on made-up five-leg cases with links up to 0.9 either
  way, within 2% of the full answer wherever that is 1% or more. The search ranks its
  five-leg parlays on the rough chance, as the promotion's boost and limits value them,
  and works out the best three of each game in full, which are all it shows. On a made-up
  slate of 16 games with three prop markets, a boost on five legs takes about 2.8
  seconds, against 1.4 for four.
- **Left out.** Six legs or more: each would take about sixteen times as long as five,
  and was not checked. A moneyline with a spread beside a prop was added next.

A moneyline with a spread beside props was added the same day
([#126](https://github.com/JustinGOrefice/SportsTools/issues/126)):

- **One team's moneyline and spread.** The final margin settles both, so the less likely
  of the two wins only when the other does: a favourite that covers has won, and an
  underdog that wins has covered. Beside props, the parlay's chance is that leg's with the
  rest, linked as measured, which assumes nothing new.
- **The favourite's moneyline with the underdog's spread** wins when the favourite wins by
  less than the points. Beside a prop its chance can be counted as the favourite winning
  with the prop less the favourite covering with it, each a pair the tool prices with its
  measured link. `scripts/narrow_win_prop.py` checks that on nflverse's player stats and
  schedules: every game of 2006 to 2025 with a half-point spread, prices for both
  moneylines and both sides of the spread and no tie, the margin removed by the power
  method, links fitted before 2018 and checked on 2018 to 2025 (1,171 games). The bar,
  set before it ran: each side of the props, pooled over the markets, within two errors
  of what happened; no market and side past three errors, and at most 3 of the 24 past
  two; and the difference closer than no link in most of them. It cleared the first two,
  the overs 1.7 errors off and the unders 0.4, with 2 cells past two errors and none past
  three, but not the third: it was closer in 12 of 24. A prop goes with its team winning
  about as much as with it covering, so the two links nearly cancel, and the difference
  and no link are within 0.0013 of each other in every cell. Passing yards' over, for one:
  9.74% ± 0.81% of player-games had both, the difference says 8.71% and no link 8.74%.
- **What is used.** The owner chose to count the narrow win as unlinked from the props, as
  the tool counts any link that does no better than none on held-out seasons: its chance,
  the two legs' chances added less 1, times the rest's. The margin and the total are
  unlinked already (`SIDE_TOTAL_LINKS`). The underdog's moneyline with the favourite's
  spread never wins and is not listed, and a moneyline with a spread on a whole number is
  still left out.
- **What else it shows.** Narrow wins happened a little more often than the prices said:
  19.1% of these player-games against 18.0%, as `scripts/same_game_sides.py` found for the
  pair alone (19.0% ± 0.8 against 18.6%).
- **Left out.** Six legs or more, and sports other than the NFL.

A same-game boost for another sport was answered plainly on 2026-12-21
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)). Before, a boost for
same-game parlays alone in another sport was told that none fit, in words left from before
five legs:

- **Another sport.** A parlay boost, or a profit boost that takes parlays, now says which
  of its sports it lists no same-game parlays for, because the links between a same-game
  parlay's legs were measured only for the NFL. A boost for same-game parlays alone in no
  measured sport says so in place of "none fits"; one that takes any parlay says it beside
  the parlay across games it recommends, which before said nothing of same-game parlays.
  The props such a boost names are no longer said to be unpaired as well, since this is
  the reason. Sports are named as "the NBA" or "college basketball", or by The Odds API's
  key for one the tool has no name for.
- **None fits.** An NFL boost for same-game parlays alone with none to list now says that
  the tool lists two or three legs from a game's moneyline, spread and total, or up to five
  with player props among them, where it said two or three.
- **Across games.** A boost for parlays across games alone no longer says its player props
  are not paired in same-game parlays, in the NFL or another sport: it takes none to pair
  them in. Its alternate lines were already left unsaid that way.
- **Left out.** Measuring another sport, which followed for college games on 2026-12-22
  (below), and same-game parlays across several games (SGP+ and SGPx), which have had an
  issue of their own since that day,
  [#223](https://github.com/JustinGOrefice/SportsTools/issues/223). Nothing new is read. It
  was tested on made-up prices only.

Early Win, which FanDuel and DraftKings both run, was measured for the NBA on 2026-12-21
and built as a kind of promotion, `early_win`, on 2026-12-22
([#189](https://github.com/JustinGOrefice/SportsTools/issues/189)). It pays a moneyline as
a win once the team leads by a margin at any point in the game, as in FanDuel's "10 up to
win", so it is worth the chance the team gets that far ahead and still loses, on top of the
moneyline's own chance:

- **Decisions it rests on.** The owner confirmed on 2026-12-22 that a lead reached in
  overtime counts, so the measure takes each team's largest lead over the whole game,
  overtime included. The owner also confirmed that day that FanDuel and DraftKings both run
  Early Win: FanDuel's is "10 up to win", and DraftKings' margin may differ, so the margin
  is a setting of the promotion and either book can be given. The owner decided that day
  too that a play on a team under 20% is warned of, not refused, and that an NBA playoff
  game is not treated differently: the regular season's figure applies. The two sources
  are the ones the owner allowed on 2026-12-21 (see "Data for other sports and Early
  Win").
- **The data.** `scripts/early_win.py` joins the two sources, each read from the public
  download its page gives into the tool's cache directory. Nothing fetched is committed:
  only the figures below are. SportsDataverse's ESPN NBA play-by-play (Data: SportsDataverse
  (sportsdataverse.org), CC BY 4.0) gives the score after each play, from its release
  files. Its main release, `espn_nba_pbp`, has since 2026-12-11 ordered the plays within
  each second of the clock by stats.nba.com's order, which makes it partly built on NBA.com,
  so the script reads `espn_nba_pbp_pre_order_2026-12`, SportsDataverse's copy of the
  release taken on 2026-12-05, built from ESPN alone. That copy may not stay (see "Data for
  other sports and Early Win"); if it is gone, the script says so and stops, and measuring
  again would wait on the owner's decision. Its betting lines are not read. Bet Better's
  set (Bet Better (betbetter.world),
  [10.17632/5mygfmbjsj.1](https://doi.org/10.17632/5mygfmbjsj.1), CC BY 4.0) gives each
  regular-season game's home win chance about 30 minutes before tip-off, with the books'
  margins taken out, and the final score. It is read from the "Download All" link on its
  Mendeley Data page.
- **The join.** By the day and the two teams, with ESPN's "LA Clippers" named "Los Angeles
  Clippers", as Bet Better names them; every other team has the same name in both. Of Bet
  Better's 5,897 games from 2021-22 to 2026-03-13, 5,879 were kept (99.7%): 1,224, 1,218,
  1,221, 1,225 and 991 by season. One had no play-by-play for its day and teams, 6 ended the
  play-by-play on a score other than the final one, and 11 had a running score that fell at
  some point, which a score never does. The play-by-play's other 266 regular-season games
  were 10 All-Star games, 233 played after Bet Better's file ends and 23 that Bet Better
  does not have.
- **The model.** A game's margin is taken as a Brownian path from 0 at tip-off, drifting
  so that the team ends ahead with its fair chance of winning, p, and wandering by a swing
  of s points over the game. The reflection principle then gives the chance it leads by m
  points at some point and still loses: exp(2zm/s) times the normal chance below
  −2m/s − z, with z the normal quantile of p. A real margin moves in baskets and swings
  more than its final spread suggests, so s is fitted on what happened, as a straight line
  in the margin over margins of 5 to 20 points at once (`promos/early_win.py`). Each team
  in each game counts once, and the errors come from whole games.
- **Fitted and checked.** Fitted on 2021-22 to 2023-24 (3,663 games), the swing is
  19.00 ± 0.26 points at a margin of 10, and 0.09 ± 0.03 less for each point more. On
  2024-25 and 2025-26 to mid-March (2,216 games the fit did not see), it beats a constant
  rate at every margin, by 3.4 to 126.5 in log-likelihood (43.6 at 10 points), and the
  first three seasons' own rate in each band of p, by 1.3 to 7.5 (7.5 at 10). Those two
  seasons were not wholly unseen, though. The figures were fitted on the first three
  seasons alone, but the form was picked after others had been scored on the two, in
  scratch scripts that are not kept, so their scores are not given here: a swing fitted
  for each margin apart, one swing for every margin, a drift with a scale of its own beside
  the swing, and a curve in the log-odds of the chance. So the gains may flatter the form
  kept a little. It runs a little low at small margins: up by 10, 630 teams led and lost
  where it gives 589, 1.8 standard errors; up by 5, 1,328 against 1,270, 2.0. From 13
  points up it is within 0.9 standard errors at every margin (up by 20, 46 against 52). Up
  by 10, by band of p:

  | Team's closing chance | Team-games | Led by 10 and lost | Model |
  | --- | --- | --- | --- |
  | Under 20% | 440 | 15.7% | 16.4% ± 1.8 |
  | 20% to 35% | 843 | 18.1% | 17.2% ± 1.3 |
  | 35% to 50% | 933 | 19.2% | 15.9% ± 1.2 |
  | 50% to 65% | 933 | 13.3% | 13.0% ± 1.1 |
  | 65% to 80% | 843 | 10.4% | 9.4% ± 1.0 |
  | 80% and up | 440 | 3.9% | 5.4% ± 1.1 |

  One band, 35% to 50%, is 2.8 standard errors off, running low. Up by 5, 15 and 20, no
  band is past 1.5. Running low in total does not mean the tool can only value the
  promotion under what it is worth. At both ends of the table it ran a little high, and the
  plays it ranks first are often long underdogs, whose chance of leading and losing is
  large beside their chance of winning: about 1.1 times it at a 15% chance, against 0.3
  times at 50%. "What it does not show" has more.
- **What is used.** The same line fitted on all five seasons (5,879 games), as the prop
  links keep their whole-sample figures where the held-out seasons agree: a swing of
  19.20 ± 0.21 points at a margin of 10, and 0.124 ± 0.026 less for each point more, from
  19.8 at 5 points to 18.0 at 20. Up by 10, that gives 14.9% for an even game, 17.5% for a
  team with a 20% chance and 7.2% for one with 80%; up by 5, 30.7% for an even game, and
  up by 20, 1.3%. Whole margins of 5 to 20 points are taken, and any other is refused.
  Past 20 the line was not fitted, and few games went that way: over five seasons, 106
  teams led by 21 and lost, 23 by 25 and 2 by 30. Fair chances from 6% to 94% are taken,
  the range of the closing chances measured (5.7% to 94.3%, 87 team-games under 10%).
- **What it does not show.** Over all five seasons, teams with a 10% to 20% chance led by
  10 and lost 128 times where the figure used gives 160, 2.8 standard errors, and a little
  less often than it gives at 5, 15 and 20 points too, though in the two seasons held out
  the band under 20% was within half a standard error. So the figure for a long underdog
  may be a little high, and the report says so. Of the teams that led by 5 and lost, 3
  first led by 5 in overtime, and at 10 points or more none did, so counting overtime, as
  the owner confirmed, changes nothing that was measured from 10 up. The closing chance is
  Bet Better's, taken about 30 minutes before tip-off. The tool uses the books' consensus
  when it reads the prices, which can be earlier.
- **The promotion.** `kind = "early_win"` takes `margin`, the lead in whole points,
  `max_stake` and the limits every kind takes: odds, teams, kickoff days and expiry, at
  either book. It is on moneylines alone, and its sport is the NBA unless another is named.
  `promos` reads the NBA's moneylines for it, with every other promotion's markets, and
  ranks every NBA moneyline it can price within the limits by expected value: the stake
  times the chance it is paid, p plus the fitted chance of leading and losing, times the
  price, less the stake. The report gives that chance, from the model fitted on 5,879
  games, and how often the bet is paid beside the play, and credits both sources in its
  notes, with links to Bet Better's DOI and to the licence. A team whose fair chance is
  under 6% or over 94% is left out, and the report says so. Beside each play on a team
  under 20%, the best one or the one with a hedge, it says the figure may be a little high,
  and under 10% that only 87 team-games were measured there. The hedge is the other team's
  moneyline at the other book, staked to even out the team winning and losing without the
  lead. When the team leads and loses both are paid, so the hedged bets are ranked by
  expected value too. The report says what both pay and how often, gives what the hedge
  locks in as the least it ends with, and says when the best play with a hedge loses money
  on average. `promos --list` shows its sport when it is not the NBA.
- **Another sport.** A promotion for another sport is kept, its prices are not read, and
  the report says "The tool values no Early Win for the NFL: how often a team that goes up
  by a margin still loses was measured only for the NBA." in place of "none fits", or
  beside the NBA play for one that covers the NBA too.
- **Left out.** Other sports, and margins under 5 or over 20. Playoff games were not
  measured, as Bet Better's set has none, and an NBA playoff moneyline is valued with the
  regular season's figure: the report's line says the figure is the regular season's, and
  its note says a playoff game is valued with it. It was tested on made-up prices only.

College basketball and college football same-game parlays were added on 2026-12-22
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)): a game's moneyline,
spread and total, two or three legs, measured as the NFL's were, on the data the owner
chose for them under "Phase 0 findings":

- **What it rests on.** `scripts/college_same_game.py` reads CollegeBasketballData's and
  CollegeFootballData's documented `/lines` operation, which gives each game's final score
  with each provider's spread, total and moneylines, through the owner's own free key,
  `CFBD_API_KEY`. Neither site calls these closing lines, so everything here rests on
  lines of unknown timing, and the report says so beside every college parlay and on the
  price check. One provider is read for each sport. In college basketball it is
  teamrankings, which has all three markets for 2013 to 2023, the most seasons of any; the
  consensus has them only for 2018 to 2023. In college football it is Bovada, with spreads
  and totals for 2019 to 2025 and moneylines from 2021; the consensus there has no
  moneylines, DraftKings' lines start in 2023 with moneylines, and ESPN Bet's start in 2023
  too but have moneylines only from 2024. The lines carry no price for
  either side of a spread or a total, so each side counts as an even chance; the
  moneylines' margin is removed by the power method, as the tool does. Bowl games and the
  basketball tournaments count like any other game, and on their own they show no link
  (below). College football is read on games between two FBS teams: those with a team
  from outside FBS, 393 of Bovada's, are read apart (below). A game is left out with no
  score, no line from the provider, no spread or no total, a spread of 0, or a push on a
  leg being measured. Its moneylines alone are left out where they are missing or make the
  other team the favourite, a sign that they and the spread were taken at different
  times: 866 basketball games and 163 football games. Fetching took 97 of the free tier's
  1,000 calls a month: 70 for basketball's 2013 to 2026 seasons, a month or two at a time,
  26 for football's 2013 to 2025, their regular seasons and postseasons apart, and one to
  check an answer's shape first. The script's default seasons take 69 of those. Before its
  first call a run now asks the site's `/info`, which costs no call, how many are left. The
  answers are kept in the tool's cache, outside the repository, and nothing fetched is
  committed: only these figures.
- **The side with the total.** Counted as won or lost, the favourite covering with the over
  has a correlation of -0.006 ± 0.005 across 45,439 basketball games and +0.043 ± 0.015
  across 4,539 football games, and the favourite winning with the over -0.013 ± 0.005
  across 46,365 and +0.004 ± 0.015 across 4,633. Postseason games alone give -0.021 ±
  0.029 across 1,202 and -0.023 ± 0.063 across 256. The link the tool takes, the latent
  correlation of the favourite's margin with the points, was fitted band by band of the
  spread, set beforehand at 5 points wide in basketball and 7 in football, on the favourite
  covering with the over, on earlier seasons, and checked on the later ones by how much it
  raised their log-likelihood against 0. As for the NFL's links, one within two standard
  errors of 0, or that the later seasons agreed with less than with 0, is 0, and one that
  holds is fitted again on every season:

  | Band | Fitted before (games) | Later seasons (games) | Every season | Used |
  | --- | --- | --- | --- | --- |
  | Basketball, up to 5 points | +0.008 ± 0.017 (8,509) | +0.23 (10,491) | +0.010 ± 0.011 | 0 |
  | Basketball, 5 to 10 | -0.022 ± 0.019 (6,833) | +1.99 (7,757) | -0.031 ± 0.013 | 0 |
  | Basketball, 10 to 15 | -0.029 ± 0.027 (3,295) | +3.10 (3,635) | -0.059 ± 0.019 | 0 |
  | Basketball, 15 to 20 | -0.044 ± 0.044 (1,274) | -2.44 (1,592) | +0.015 ± 0.029 | 0 |
  | Basketball, over 20 | +0.166 ± 0.055 (790) | -0.88 (1,263) | +0.109 ± 0.034 | 0 |
  | Football, up to 7 points | -0.006 ± 0.050 (988) | -0.10 (1,134) | +0.013 ± 0.034 | 0 |
  | Football, 7 to 14 | -0.102 ± 0.065 (584) | -2.71 (573) | -0.020 ± 0.046 | 0 |
  | Football, 14 to 21 | +0.130 ± 0.083 (349) | +2.40 (318) | +0.166 ± 0.060 | 0 |
  | Football, over 21 | +0.237 ± 0.086 (309) | +8.33 (284) | +0.320 ± 0.060 | +0.320 |

  Basketball is fitted on 2013 to 2018 and checked on 2019 to 2023; football on 2019 to
  2022 and checked on 2023 to 2025. In college football a favourite giving more than 21
  points covers with the over more often than unlinked chances say: across those 593
  games both came in 32.0% of the time, where unlinked chances gave 26.9%. Elsewhere no
  link held, so the tool counts the two as unlinked. That is not the NFL's finding, a link
  measured near 0 on every season: in basketball, a favourite giving 5 to 15 points
  leans a little the other way (-0.031 and -0.059 on every season, and the later seasons
  agreed with the earlier fits), and in football one giving 14 to 21 leans with the over
  (+0.166), but neither earlier fit was two errors from 0; in basketball one giving more
  than 20 leans with the over too (+0.109), though the later seasons did not agree. In
  those bands the link stays 0, and only the side with the total that the lean makes
  likelier is listed, as the owner decided (below). Each band takes in its top, as the
  script puts the games: a favourite giving exactly 10 points is in the 5 to 10 band, and
  one giving exactly 14 in the 7 to 14 band, which leans no way.
- **The moneyline with the total.** The same fit and check was run on the favourite winning
  with the over, from each game's moneyline:

  | Band | Fitted before (games) | Later seasons (games) | Every season | Held |
  | --- | --- | --- | --- | --- |
  | Basketball, up to 5 points | +0.001 ± 0.017 (8,474) | +0.00 (9,975) | +0.001 ± 0.012 | no |
  | Basketball, 5 to 10 | -0.027 ± 0.021 (6,865) | +2.86 (7,445) | -0.043 ± 0.015 | no |
  | Basketball, 10 to 15 | -0.082 ± 0.036 (3,246) | +1.14 (3,494) | -0.070 ± 0.025 | yes |
  | Basketball, 15 to 20 | -0.228 ± 0.194 (269) | -10.91 (1,463) | +0.063 ± 0.063 | no |
  | Basketball, over 20 | too few (19) | (833) | +0.124 ± 0.128 | no |
  | Football, up to 7 points | +0.098 ± 0.062 (633) | -0.20 (1,050) | +0.065 ± 0.039 | no |
  | Football, 7 to 14 | -0.182 ± 0.088 (365) | -7.95 (570) | +0.005 ± 0.055 | no |
  | Football, 14 to 21 | +0.165 ± 0.121 (231) | +1.18 (319) | +0.186 ± 0.089 | no |
  | Football, over 21 | -0.081 ± 0.196 (118) | +0.23 (203) | -0.108 ± 0.131 | no |

  Few big basketball favourites had a moneyline before 2019, and Bovada's football
  moneylines start in 2021, so the earlier fits rest on fewer games. In basketball, where
  the favourite gives 10 to 15 points, winning with the over held up as less likely, a
  link of -0.070, which the tool has counted since 2026-12-23 for legs won where a team
  wins ("Fixed for the best parlay" below). In football past 21 points the favourite
  winning did not go with the over as covering did.
- **Games with a team from outside FBS.** On Bovada's lines for 2020 to 2025, 393 college
  football games had a team from outside FBS: 332 with an FBS team, nearly all an FCS team
  visiting, and 61 between two FCS teams; 353 of them were in a season's first four weeks.
  In 248 the favourite gave more than 21 points. There the link is
  stronger: fitted on 2020 to 2022 at +0.565 ± 0.108 (123 games), it raised the
  log-likelihood of 2023 to 2025 (125 games) by 10.66, and on every season it is +0.582 ±
  0.075. Read together with the games between two FBS teams, as this entry first had it,
  the band came to +0.401 ± 0.048 across 841 games, which counted a favourite covering
  with the over about 4.6% too likely in a game between two FBS teams. Bovada's lines on
  such games swung by season (none in 2019, 108 in 2021, 6 in 2024, 126 in 2025). The
  split by division was made after a review saw it. The tool cannot tell these games
  apart, since The Odds API names only the teams, so it counts +0.320 for every game past
  21 points and lists only the legs that link makes likelier: the favourite's spread with
  the over, or the underdog's with the under. In a game with an FCS team those come out a
  little less likely than they were, the cautious side, and the others, which would come
  out too likely, are not listed.
- **Other providers agree, for nothing more.** Read the same way from the cache, each on
  its own seasons, fitted on the earlier ones and checked on the later, as `--first`,
  `--last` and `--split` give them. In college football, between two FBS teams, the link
  past 21 points held on every one: teamrankings' for 2013 to 2022, split after 2017,
  +0.298 ± 0.045 on every season (1,085 games; it has lines only for games between two
  FBS teams); the consensus's for 2017 to 2023, split after 2019, +0.253 ± 0.061 (609);
  DraftKings' for 2023 to 2025, split after 2024, +0.341 ± 0.093 (239); and ESPN Bet's,
  split the same, +0.423 ± 0.090 (230). For 14 to 21 points every one leans with the over
  on every season, +0.164 to +0.298, but none held: each earlier fit was within two errors
  of 0 or the later seasons disagreed. In college basketball, with teamrankings split
  after 2018, the consensus's 2018 to 2023 after 2020, numberfire's 2013 to 2021 after
  2017 and ESPN BET's 2023 to 2026 after 2024: over 20 points every one put the link
  between +0.10 and +0.18 on every season, but only ESPN BET's check held it. From 5 to 15
  points every one leans the other way, -0.020 to -0.075 on every season; the consensus's
  check held -0.075 for 10 to 15 points (at a split after 2018 its earlier fit rests on
  one season and does not), and its winning with the over held -0.054 for 5 to 10. The
  others' winning with the over for 10 to 15, -0.050 to -0.076, did not hold.
- **The moneyline with the spread**, on half-point spreads with both moneylines, as
  `scripts/same_game_sides.py` checks the NFL's. How often both won, against the chance
  `sides_chance` works out from the two legs:

  | Pairing | Basketball, 22,123 games | Its chance | Football, 1,703 games | Its chance |
  | --- | --- | --- | --- | --- |
  | Favourite's moneyline + its spread | 50.5% ± 0.3 | 50.0% | 51.3% ± 1.2 | 50.0% |
  | Underdog's moneyline + its spread | 27.2% ± 0.3 | 28.0% | 26.3% ± 1.1 | 25.4% |
  | Favourite's moneyline + underdog's spread | 22.3% ± 0.3 | 22.0% | 22.4% ± 1.0 | 24.6% |
  | Underdog's moneyline + favourite's spread | 0% | 0% | 0% | 0% |

  The first two are each one leg's own chance: basketball's underdogs won a little less
  often than teamrankings' moneylines said, 2.5 errors, which every bet on them shares, as
  for the NFL. The third, the favourite winning by less than the points, is the two legs'
  chances added less 1, so a small error in either moves it most. In basketball it is 0.8
  errors from its chance, and no band of spreads or third of the seasons is further than
  the closest games, up to 5 points, at 2.0 errors under. In football it came in 2.2 errors
  short, 2.8 in the 7 to 14 band, and short on DraftKings' lines (1.3 errors) and ESPN
  Bet's (1.4) as well. So as first built it was listed in college basketball and not in
  college football. The bar of two errors on every game was set after the first run had
  shown these figures. Since 2026-12-23 college football's is listed too, at the share of
  its chance that it came in at (below).
- **Three legs**, as `scripts/same_game_three_legs.py` checks the NFL's: the six cells of a
  game's moneyline, half-point spread and total, on the games with both moneylines and no
  push on the total, on the later seasons. Those seasons also chose which bands keep a
  link, so this is no check of the link apart from the table above: it shows how the six
  parlays land. In basketball, on 2019 to 2023 (12,407 games), the links kept, all 0,
  leave the log-likelihood where 0 does, and each cell is within 1.82 errors of what
  happened. In football, on 2023 to 2025 (1,052 games), the links kept raise the
  log-likelihood by 2.00 against 0. Unlinked, the favourite's moneyline and spread with the
  over came in 299 times where 263.0 were expected, 2.6 errors over, and the narrow win
  with the over 106 times where 131.9 were, 2.5 under; with the links, 2.2 errors each. The
  first is counted short of what happened, the cautious side. The narrow win goes with a
  total only up to 14 points, where it is counted at a share of its chance (below).
- **Fixed for the best parlay, 2026-12-23.** Two choices kept out parlays that could be the
  best of their game. The owner asked for both to be fixed "to focus on the best parlay".
  How each is counted was worked out in building it, and is not the owner's decision:
  - *College football's favourite winning by less than the points.* It falls short only up
    to 14 points. As a share of the chance the two legs' own chances give:

    | Lines, seasons | Up to 14 points (games) | Past 14 points (games) |
    | --- | --- | --- |
    | Bovada, 2021 and 2022 | 0.891 ± 0.096 (472) | 0.949 ± 0.092 (167) |
    | Bovada, 2023 to 2025 | 0.800 ± 0.073 (763) | 1.032 ± 0.069 (301) |
    | Bovada, both | 0.834 ± 0.058 (1,235) | 1.002 ± 0.055 (468) |
    | DraftKings, 2023 to 2025 | 0.846 ± 0.070 (901) | 1.044 ± 0.066 (320) |
    | ESPN Bet, 2024 and 2025 | 0.868 ± 0.065 (1,070) | 1.013 ± 0.062 (363) |

    So up to 14 points it is counted at 0.83, the lowest of the three providers' own figures,
    and past them whole (`NARROW_WINS`). Those are on different seasons, from where each
    one's moneylines start: Bovada's on 2021 to 2025, DraftKings' on 2023 to 2025 and ESPN
    Bet's on 2024 and 2025. On 2024 and 2025 alone, Bovada's is 0.735 ± 0.089 (515 games)
    and DraftKings' 0.778 ± 0.081 (679), so 0.83 is above both there, by 1.1 and 0.6 of
    their errors. It is ranked with the game's other parlays at that chance and is listed
    only where it is the best of them. The price to expect of it does not count the share,
    since a book need not have seen it, so the share lowers what it is worth and lengthens
    no price. With the over it came in 101 times and with the under 82, where 93.6 of each
    are expected at that share. Past 14 points the bands lean, so it goes with no
    total there. The owner chose that on 2026-12-22 for college basketball's bands that
    lean, when football's was not listed, and using it for football was Claude's choice in
    building it. Two cautions: the cut at 14 points was chosen after the figures were seen,
    and 2021 and 2022 alone are not two errors from 1, so this rests on the later seasons
    and on the three providers agreeing.
  - *A college basketball moneyline with the total where the favourite gives 10 to 15
    points.* The link of -0.070 for winning is counted for legs won where a team wins:
    either moneyline with the total, and the underdog's beside its own points
    (`Band.winning`). Covering stays at 0. The band leans to the under, so the favourite's
    moneyline goes with the under and the underdog's with the over. The link was fitted on
    the favourite winning, so each team was counted. On teamrankings' lines the underdog
    won with the over 412 times, where 384.3 were expected unlinked and 420.2 at the link,
    and the favourite with the under 3,041 times, where 2,985.7 and 3,021.6 were. Every
    provider puts it between -0.050 and -0.076 on every season, though only teamrankings'
    check held.
- **What is used.** `SIDE_TOTAL_LINKS` in `src/sportstools/promos/same_game.py` keeps each
  sport's bands of the spread, each with its link and whether a moneyline goes with the
  total at it. The NFL's is 0 with a moneyline. College basketball's is 0 throughout, with
  a moneyline, and -0.070 for winning from 10 to 15 points. College football's is 0 up to
  21 points, and +0.320 past them, without a moneyline: of the 321 games past 21 points
  with moneylines, the underdog won with the over 12 times, where unlinked chances gave 6.9
  and the link 3.3. Without a moneyline, a moneyline goes with the total only beside its
  own team's spread, which it does not narrow. Each band also leans one way or none
  (`Band.lean`): its link's way where it has one, and where it has none, the way the data
  leaned on every season and every provider though no link held. College basketball's bands
  are up to 5 points, leaning no way; 5 to 10 and 10 to 15, leaning to the under; 15 to
  20, no way; and over 20, to the over. College football's are up to 14, no way; 14 to 21, to the
  over; and over 21, to the over with its link. Where a band leans, only the legs its lean
  makes likelier are listed, each at the chance its link gives (above, and "Decided by the
  owner" below): leaning to the over, the favourite's side with the over and the
  underdog's with the under, and leaning to the under, the other two. A moneyline counts
  as its own team's side. The tool works out which legs a lean makes likelier from the
  legs' chances, as the sign of how their chance together moves as a link grows from 0
  (`_likelier`). The favourite winning by less than the points wins on a part of the
  margin between the two sides', so which way it leans turns on how winning and covering
  each go with the total. In college basketball from 5 to 10 points,
  winning with the over at -0.043 ± 0.015 and covering at -0.031 ± 0.013, counted apart,
  put it with the over, where one link for both would list it, a little less likely than
  unlinked for a favourite of 75% or less; past 20, winning is +0.124 ± 0.128. So where a
  band leans it is not listed with the total. A college moneyline with the total in a game
  whose spread was not read is not listed, since its band is not known, so a promotion
  whose same-game parlays could pair them reads the spreads even when it names none
  (`needs_spread`), for a credit more, and even where the Pennsylvania markets list leaves
  them out at its book, which the report then says: otherwise it would list such a pair
  only when another promotion read the spreads, and its own price check would find none.
  Where the link makes the legs likelier, the parlay is ranked at the likely price it
  gives, as a prop's link is.
- **What is listed.** A parlay boost that covers college basketball or college football
  lists those games' parlays beside the NFL's, as above. The report names the sport in
  each note, says that its lines were of unknown timing, what the data lean towards beyond
  the links counted and which side with the total each leaning band lists, and credits the
  site: "Data provided by CollegeBasketballData.com." or "Data provided by
  CollegeFootballData.com.", as their terms suggest. The price check for a college parlay,
  on the command line and on the web page, says the same about the lines and gives the
  credit. A bet logged from one, by the command it prints or from the web app, is logged
  under its sport. A boost that names player props says that none are paired in college
  games. An NBA boost still said that none of its same-game parlays are listed, until the
  NBA was added (below). A boost for same-game parlays alone that finds no college pair to
  list says which pairs the bands leave out, the way each leaning band lists among them.
  Sleeper's player list is read only for a boost that names player props in the NFL, and
  the report blames it only then. The web page checks a same-game price on the prices the
  page read for every promotion, so a promotion that names fewer markets than another is
  checked on the parlays the page lists. The command line's check does the same while the
  report's prices are kept, at no cost. A same-game parlay with a spread or a total on a
  whole number, which the bands' edges often are, says that it can push, in the list and in
  the price check, as a parlay across games does. It was tested on made-up games and prices
  only.
- **Left out.** Player props in college games: how a prop goes with its game was measured
  only for the NFL, and Pennsylvania's licensed books may not offer college player props
  at all ("Pennsylvania and college player props"). The NBA, which waited for closing
  lines then and was added the next day without them (below). Same-game parlays across
  several games (SGP+ and SGPx), which the owner moved to an issue of their own on
  2026-12-22, [#223](https://github.com/JustinGOrefice/SportsTools/issues/223).
- **Decided by the owner.** The checks left at 0 three links the data lean away from:
  college football's for 14 to 21 points, +0.166 on every season and +0.16 to +0.30 on
  every provider; college basketball's for 5 to 10 and 10 to 15 points, -0.031 and -0.059
  on every season and negative on every provider, with the consensus's check holding 10 to
  15; and college basketball's over 20 points, near +0.11. With those links at 0 and every
  side listed with the total, as first built, a favourite covering with the under, or an
  underdog covering with the over, was counted a little likelier than the data say in
  football's 14 to 21 band and basketball's over 20, and the favourite with the over and
  the underdog with the under in basketball's 5 to 15. On 2026-12-22 the owner decided to
  keep those links at 0 for pricing and to list in those bands only the sides with the
  total the lean makes likelier, as past 21 points in college football, so the tool may
  count such a parlay a little less likely than it is but never likelier. Counting the
  leaned figures, and keeping every pair listed at 0, were not chosen. This entry also said
  that the owner had kept three other choices as built, which the owner had not said. On
  2026-12-23 the owner kept one of them: games with a team from outside FBS, which link past
  21 points at about +0.58, not +0.32, are not told apart. The other two are the ones fixed
  above ("Fixed for the best parlay"). On 2026-12-22 the owner also said yes to two
  smaller choices: a promotion's limits name its one sport when it is not its kind's own,
  the NFL, or the NBA for an Early Win, so a boost for college games alone says which; and
  a promotion whose same-game parlays could pair a college moneyline with the total reads
  the spreads for a credit more, as above. None of these stays open.
- **Decided by the owner, later that day.** In college basketball's leaning bands the
  favourite winning by less than the points is not listed with the total ("What is used").
  That was chosen in review, as a reading of the owner's rule that such a parlay is never
  counted likelier: winning and covering, measured apart, put the pair one link would list
  a little less likely than unlinked, though the gap is within the errors. On 2026-12-22
  the owner chose to keep it out, as built, rather than list it again. College football's
  narrow win, first listed on 2026-12-23, goes with no total past 14 points either: that
  was Claude's choice in building it ("Fixed for the best parlay"). On 2026-12-22 the owner
  also said yes to measuring the college links again on closing lines, should a documented
  source of them be allowed. That waits: the one found, The Odds API's historical odds, is
  paid, and paid data is parked ("Paid data: parked").

NBA same-game parlays were added on 2026-12-23
([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)): a game's moneyline,
spread and total, two or three legs, measured without past spreads and totals. No source
allowed so far has those for the NBA, and paid data is parked. Asked that day whether they
could be measured with the free data already approved, and told that it is a weaker method
than closing lines, the owner said yes. Measuring them on Bet Better's closing win chances,
with a spread worked out from the win chance and a typical total from each team's other
games, was Claude's choice in building it:

- **How it was measured.** `scripts/nba_same_game.py` reads Bet Better's NBA set ("Bet
  Better" under "Phase 0 findings"), the one Early Win was fitted on: the home team's
  margin-free win chance about 30 minutes before tip-off, and the score, for every
  regular-season game from 2021-22 to mid-March 2026. It fetched nothing new. Two figures
  stand in for the lines. A game's spread is the point of the normal curve that gives its
  win chance, times 11.9 to 12.7 points. Its total is the average of the season's other
  games, plus 0.87 to 0.93 of how far each team's other games came from that average, less
  0.3 to 0.6 of a point to put half the games over. A game's own score is taken out before
  its total is worked out, and those scales come from the seasons up to 2023-24 other than
  its own, so its score counts in neither figure. That leaves 5,896 of 5,897 games, one
  having no favourite. The margin comes within 13.4 points of the spread worked out and the
  points within 18.6 of the typical total (standard deviations); the points alone vary by
  20.2.
- **How far the method can be trusted.** The same script runs it on the NFL and both college
  sports, whose lines are known, and measures each link twice on the same games, on the
  lines and on the figures in their place. The error of the difference is worked out game
  by game, since both rest on the same scores:

  | The favourite covering with the over | Games | On the lines | In their place | Apart |
  | --- | --- | --- | --- | --- |
  | NFL, 2006 to 2025 | 5,000 | -0.015 ± 0.023 | -0.008 ± 0.022 | +0.007 ± 0.014 |
  | College basketball, 2013 to 2023 | 42,598 | -0.012 ± 0.008 | -0.019 ± 0.008 | -0.007 ± 0.005 |
  | Basketball, 5 to 10 points | 13,257 | -0.028 ± 0.014 | -0.042 ± 0.014 | -0.014 ± 0.009 |
  | Basketball, 10 to 15 | 7,128 | -0.056 ± 0.019 | -0.048 ± 0.019 | +0.009 ± 0.012 |
  | Basketball, over 20 | 371 | +0.083 ± 0.082 | +0.173 ± 0.080 | +0.090 ± 0.073 |
  | College football, 2021 to 2025 | 3,541 | +0.088 ± 0.027 | +0.087 ± 0.026 | 0.000 ± 0.018 |
  | Football, 14 to 21 points | 558 | +0.179 ± 0.066 | +0.168 ± 0.065 | -0.011 ± 0.052 |
  | Football, over 21 | 219 | +0.408 ± 0.095 | +0.398 ± 0.094 | -0.011 ± 0.063 |

  Across the three sports, every band, and winning as well as covering, there are 30 such
  pairs. On every season together all are within two errors of each other, and those of
  more than 1,000 games within 0.04. On half the seasons they can be further apart: to 2015,
  the seasons the NFL's are fitted on, its covering is +0.048 in their place and +0.008 on
  the lines, apart by 0.040 ± 0.019, though neither is two errors from 0. By the rules below
  the two agree in 25. In four of the other five the figures in their place lean where the
  lines do not, which lists fewer parlays, and in one the lines held a link that the figures
  only lean to. So the method shows a link the size of college football's past 21 points as
  the lines do, though on these 219 games both only lean, and it gave the NFL none. A link
  looks a little smaller this way than it is: on scores made up with one of 0.10, on the
  NBA's own schedule and win chances, it showed 0.095, where the lines made up with them
  showed 0.098 (300 runs of a check outside the script). It cannot tell a link of a few
  hundredths from none, nor, in a band of a few hundred games, one of a tenth. None of those
  sports is the NBA, so that it does as well there is a judgement, not a measurement.
- **What was found.** The rules were set before the NBA was read, as the college sports'
  were: bands of the spread with tops at 5, 10 and 15 points, fitted on 2021-22 to 2023-24
  and checked on 2024-25 and 2025-26, Early Win's split. A link within two standard errors
  of 0, or that the later seasons agreed with less than with 0, is 0. One that does not
  hold but is two errors from 0 on every season together leans:

  | Band | Fitted before (games) | Later seasons (games) | Every season | Used |
  | --- | --- | --- | --- | --- |
  | Covering, up to 5 points | +0.015 ± 0.037 (1,844) | +0.15 (972) | +0.021 ± 0.030 | 0 |
  | Covering, 5 to 10 | +0.049 ± 0.046 (1,175) | -0.06 (766) | +0.038 ± 0.036 | 0 |
  | Covering, 10 to 15 | -0.072 ± 0.066 (570) | -1.39 (419) | -0.008 ± 0.050 | 0 |
  | Covering, over 15 | -0.197 ± 0.164 (87) | -2.16 (63) | +0.021 ± 0.128 | 0 |
  | Covering, every game | +0.008 ± 0.026 (3,676) | +0.29 (2,220) | +0.022 ± 0.020 | 0 |
  | Winning, up to 5 points | +0.033 ± 0.037 (1,844) | +0.27 (972) | +0.035 ± 0.030 | 0 |
  | Winning, 5 to 10 | +0.074 ± 0.049 (1,175) | -0.03 (766) | +0.058 ± 0.038 | 0 |
  | Winning, 10 to 15 | +0.028 ± 0.077 (570) | +0.28 (419) | +0.058 ± 0.060 | 0 |
  | Winning, over 15 | +0.206 ± 0.231 (87) | +0.21 (63) | +0.222 ± 0.198 | 0 |
  | Winning, every game | +0.047 ± 0.027 (3,676) | +0.89 (2,220) | +0.047 ± 0.022 | 0, leans |

  No link held, so every parlay is counted at the unlinked chance. No band leaned alone
  either. But the favourite winning with the over is above 0 in every band, and on every
  game it leans. By season it is +0.080, -0.040, +0.106, +0.027 and +0.073. Taking that
  lean was settled after the figures were seen. It is the cautious choice: it only takes
  parlays off the list. Covering went the same way, but by about one error, not two. By
  season it is +0.087, -0.096, +0.032, +0.018 and +0.079. Chance alone would put them that
  far apart about one time in 30. With each total worked out from the games before it
  alone (`--earlier`, 5,501 games), covering is +0.001 ± 0.021 and winning +0.039 ± 0.023,
  just short of leaning. As counts, the favourite won with the over in 2,058 games and the
  underdog in 899, where 2,010 and 947 were expected from how often each won and how often
  games went over.
- **What is used.** The NBA has one band in `SIDE_TOTAL_LINKS`, with a link of 0, which
  leans to the over. So a side, by a moneyline or a spread, goes with the total only as the
  favourite's with the over or the underdog's with the under; and three legs are the
  favourite's moneyline, its spread and the over, or the underdog's, its spread and the
  under. As first built that day, a spread went with either total (below). With one band, no
  spread has to be read to list a moneyline with the total, so no boost costs a credit
  more. The favourite's moneyline with the underdog's spread is not listed (the NBA is not
  in `NARROW_WINS`): the spread worked out from the win chance would only give that chance
  back, so there is nothing to check it on.
- **A spread with the total, decided by the owner.** By the owner's rule for the college
  sports, where a link leans, a parlay may be counted less likely than it is but never
  likelier. Covering does not lean by that rule, so a spread was first listed with either
  total, as in the NFL. Three of the nine kinds of a side with the total then listed, of
  eleven kinds in all with each team's moneyline beside its own spread, could be counted a
  little too likely: the favourite's spread with the under, the same beside its moneyline,
  and the underdog's spread with the over. At the +0.022 measured, one counted at 25.0%
  lands 24.7% of the time. Two standard errors further it lands 24.0%, or 23.6% if seasons
  really differ as much as these five did, which makes the error ± 0.033. A 25% boost makes
  about 8% of the stake on two legs at -110 and about 5% on three legs. At 24.7% those are
  about 6% and 3.5%, at 24.0% about 3% and 1%, and at 23.6% two legs make 1.6% and three
  lose 1%. The question the owner first said yes to, at 5:14 PM Eastern on 2026-12-23, gave
  none of these figures. But the owner had been told at 1 PM Eastern that day that a parlay
  shown at 25% could be about 24%, and #236's description gave the figures. Shown what was
  measured and the worst of it later that evening, the owner chose to list a spread only as
  the favourite's with the over or the underdog's with the under. That leaves six kinds of
  a side with the total, and none of those three, or eight kinds in all.
- **What stays uncertain.** Favourites giving more than 15 points were 150 games, which say
  little alone. Playoff games were not measured and are counted the same, as Early Win's are.
- **What the report says.** Beside every NBA parlay, and on the price check, it says that
  the NBA was measured without past spreads and totals and that this is weaker, what was
  found and which parlays are listed for it, that playoff games were not measured, and the
  credit Bet Better's licence asks for. A boost for same-game parlays alone with none to
  list says which NBA pairs are left out.
- **A boost on 3 legs or more.** The owner is offered boosts for an NBA same-game parlay of
  3 legs or more ([#223](https://github.com/JustinGOrefice/SportsTools/issues/223)). With
  no props measured, three legs from one NBA game are always its moneyline, its spread and
  its total, and the first two pay about what one does, so three legs pay about what two do.
  On made-up prices a 25% boost makes about $0.40 to $0.60 on average on a $10 stake that
  way, where two legs would make about $0.80, and a 5% boost loses. A book may refuse the
  moneyline beside the spread, and then no other parlay listed would do. The report now
  says all of that, with what the best of them is worth, in place of "try the next one", in
  the NBA and in the college sports, where the same is true. It was tested on made-up games
  and prices only.
- **Left out.** Player props in NBA games, which need past lines or a measurement of their
  own, and same-game parlays across several games (SGP+ and SGPx,
  [#223](https://github.com/JustinGOrefice/SportsTools/issues/223)). Measuring the NBA
  again on closing lines waits for a documented source of them to be allowed.

SGP+ and SGPx, a same-game parlay with legs from other games in one bet, were built on
2026-12-28 ([#223](https://github.com/JustinGOrefice/SportsTools/issues/223)):

- **What was read.** The books' Pennsylvania pages refuse an automated reader, so on
  2026-12-27 their rules were read as each filed them with the Massachusetts regulator
  ("Sportsbook terms"). Pennsylvania's may differ. Neither names SGP+ or SGPx, gives a most
  number of games or legs, or says how a promotion counts legs. Both say that a void leg comes
  out of a same-game parlay, which is priced again on the legs left and stands, and DraftKings
  says the same of a push. Two guides, not the books' own, say that one same-game parlay with a
  single leg from another game is enough:
  [OddsShopper's](https://www.oddsshopper.com/articles/betting-101/how-to-combine-same-game-parlays)
  of 2026-07-19 for FanDuel and [ATS.io's](https://ats.io/sportsbooks/draftkings/sgpx) of
  2026-12-07 for DraftKings.
- **How legs are counted, decided by the owner.** On 2026-12-28 the owner chose to count every
  leg, so two from one game and one from another are three. The guide for FanDuel counts them
  that way. The report and the price check say that the rules that could be read do not, and to
  check that the app shows the boost before placing one.
- **What it is worth.** Worked out before it was built, for a 25% boost on three legs or more
  and a $10 stake, on four made-up NBA games with the spread and the total at -110 a side and
  these moneylines: -260/+215 giving 6.5 points, -165/+140 giving 3.5, -360/+290 giving 8.5
  and -140/+120 giving 2.5. A book's price for a same-game parlay is its own, so the second
  column has it 3% shorter:

  | The bet | At the price expected | Its same-game part 3% shorter |
  | --- | --- | --- |
  | Three games, a leg from each | +$0.91 | +$0.91 |
  | Two legs of one game and one of another | +$0.82 | +$0.48 |
  | Two legs of one game and one from each of two others | +$0.73 | +$0.39 |
  | Three legs of one game | +$0.56 | +$0.22 |
  | Two legs from each of two games | +$0.56 | -$0.08 |

  So on such prices it helps a boost that takes no parlay across games, as DraftKings' "SGP(x)"
  boost does not, or a day with too few games for one. Two same-game parlays in one bet were
  never worth more than one with a single leg, so they are not tried.
- **How it is entered.** `sgp_plus = true` on a parlay boost, or on a profit boost that takes
  parlays, beside `parlay_type`, which cannot then be `across_games`. The Promotions form has
  a box for it.
- **What is listed.** `src/sportstools/promos/sgp_plus.py` lists up to three, each on another
  game's same-game parlay, of three to five legs, whichever number is worth the most. The
  same-game part is any that the tool would list for its sport, player props in the NFL
  included, and each other leg is from a game of its own. The promotion's odds limits hold the
  whole bet's price, so they are not put on the same-game part alone, and a bet longer than the
  bet log takes is left out.
- **A moneyline beside a spread.** An app may refuse the two from one game, and on made-up NFL
  and college basketball prices all three listed often had them. So where all of those worth
  taking do, the best without the two is listed as well if it is worth taking, in place of the
  last where there are three, and the report says which parlays do not have both from one game.
- **The search.** It builds on a few same-game parlays of each game: of each number of legs,
  the one worth the most, the one that gives the least away, the likeliest and the longest. One
  leg beside them is tried from every other game, and two or three from a short list of the
  best, longest and shortest legs. So the best bet can be missed, whatever its number of legs.
  Against trying every bet on random made-up slates of three to six games, with three or
  four legs, it found the best in 94% of 932 with no odds limits, 93% of 930 with a shortest
  price and 87% of 1,551 with a longest. It never came back with none where there was one, and
  fell short by less than a cent on average on a $10 stake, and by $0.55 at most. With a
  shortest and a longest price within 500 points of each other, it came back with none on 57
  of 6,453 slates that had one, and on 18 of those the best was worth taking. So the report
  says that the tool found none, not that none fits.
- **Checking and logging.** They are numbered on from the same-game parlays, so the price check,
  on the command line and in the web app, takes them by number. The web app's form logs the bet
  with each leg on its game. The printed `bets add` command leaves the legs to be matched, as
  for any parlay, and names one sport, so for legs in more than one sport the price check says
  to log it from the page, or to match each leg with `bets leg`, giving `--sport` for one in
  another sport. Two of its legs are on one game, so it gets no closing price. Every leg of one
  typed in can be matched all the same since later that day, from the page and the command
  line ("Phase 6").
- A college boost on moneylines and totals that takes one reads the spreads as well, for a
  credit, since the pair it is built on needs its game's spread (`needs_spread`).
- **Left out.** NBA and college player props, as before. It was tested on made-up games and
  prices only.

On 2026-12-31 the promotions began to count the chance of a push
([#368](https://github.com/JustinGOrefice/SportsTools/issues/368)), which until then was only
named after the bet was picked. On made-up prices, with a 30% boost and a $50 stake, a spread
of 3 was picked at $4.65 over a total at $4.58; with the 10% of games that land on 3 counted
it is worth $4.19, and the total is picked. Built that day:

- **The chance** is the smart bets' own, from `smart_bets/pushes.py`: the share of past NFL
  games that ended on the line, which for a spread goes by the game's own ("How often a spread
  or a total pushes" below). The fair chance is of winning if it is not a push, so a bet
  wins that chance of the rest of the time, and a push is worth what the table at the top of
  this phase says. The promotions page, a bet logged from it and the command line all count it
  alike, so the bet logged is the one shown. nflverse's results are read only once a promotion
  covers a line that can push, and kept for a day, as they are for the smart bets. They can
  fail to be read, or be read again, between loading the page and pressing Log it, so a bet not
  found then is looked for as the page would have picked it: with the last results read, or
  with no push counted.
- **A hedge** at the same number pushes with the bet. What it locks in is held only when it is
  not a push, so the hedged bets are ranked by that amount for the rest of the time and by what
  a push is worth for its own, and the report says how often and what comes back.
- **Parlays across games** are valued over every way their legs can push, exactly: the
  products are summed by how many legs are out and not one by one, except where a cap on the
  boost's extra depends on which. Tests check them against every outcome counted one by one.
  The search for a parlay was made quicker to pay for it, which covers the cost on some slates
  and not on others. A boost on 3 legs or more was timed on three made-up slates of 16 games at
  8 books with 40 alternate lines each, twice before the change and twice after it, on the
  owner's computer. With the lines a whole point apart it went from 47 seconds to 62 and 64.
  With them half a point apart it went from 62 seconds to 69 and 73 on one slate, and from 123
  and 139 to 92 and 108 on the other, whose boost had a cap. One on 3 legs of the main lines
  took under a second both times.
- **What leaves it out.** Same-game parlays, SGP+ and SGPx, which the books price again,
  player props, and every other sport, whose chances are not measured. Those keep their
  sentence that a push is left out. So does every line when nflverse's results cannot be read,
  and the report then says that once.

**What a push is worth.** No book's terms were read for what becomes of a promotion after a
push, so each of these is a careful reading and not the books' own words. The owner confirmed
the first six on 2026-12-31. The seventh is Claude's:

1. A profit boost, a no-sweat bet and a boosted price are used up by a push. If a book gives
   the promotion back, such a bet is worth more than the report says.
2. A bonus bet that pushes comes back as a bonus bet, counted at 70% of its face value, as one
   won from a promotion is. That can be more than the best use of it now makes, so a bonus bet
   leans a little towards a line that can push.
3. A bet-and-get earns no reward on a push, whether it pays win or lose or only on a win, and
   also when the terms count the amount wagered over several bets. This one moves a value the
   most, since the reward is most of it.
4. A deposit match's bet that pushes does not count towards the wagering and is made again, so
   its value is the same with a push or without.
5. A parlay's leg that pushes comes out, and the legs left are paid at the product of their own
   prices, with the boost the promotion gives for that many legs and none where it gives none.
   A profit boost that takes singles too keeps its boost with one leg left. When every leg
   pushes, the stake comes back.
6. Parlay insurance refunds nothing once a leg has pushed, since fewer legs are left than it
   asks for.
7. A promotion's limits on odds and on legs are checked when the bet is placed, and not again
   once a leg has pushed.

**How often a spread or a total pushes.** Until 2026-12-31 a spread was counted as a push as
often as past games that closed at its number landed on it, whatever its own game's spread was.
That was too often for an alternate line far from the game's own. The owner decided that day, as
Claude recommended, that a spread goes by its game's own spread, in the promotions and the smart
bets alike ([#368](https://github.com/JustinGOrefice/SportsTools/issues/368)). How it does is
Claude's choice:

- **Which past games.** Those whose closing spread was nearest to this game's own, at least 400
  of them as before, and never some of the games closed at one line without the rest. The chance
  is the share that ended with the margin that makes the line a push: the favourite winning by
  the points it gives, or the underdog by the points it gives. Both sides of a line get the same
  chance. For a game with no favourite it is half the share that either team won by that many.
  At the game's own spread it is exactly what it was.
- **The game's own spread** comes only from prices already read, so it costs no credit. It is the
  median of the books' main spreads, each book once. Where only alternate spreads were read it is
  the one whose two sides are priced nearest to even, if that is within 10 points of chance of
  even. Where neither can tell, the line goes by its own number as before. Every spread of a game
  goes by the same one, so a hedge pushes as often as its bet and the bet logged is the one shown.
- **What it changes.** Of nflverse's 514 games since 2015 closed within half a point of 7, the
  underdog won by exactly 3 in 5.1% and by exactly 7 in 1.8%, where 10.3% and 7.4% were counted,
  and the favourite won by exactly 3 in 6.0%. On made-up prices, with a 30% boost and a $50 stake,
  an underdog of 7 giving 3 at +320 was valued at $3.94 and is at $4.17, so a total worth $4.00
  no longer takes its place. A main line moves too where the book's is not the median: at -3 in a
  game of 2.5, 9.1% is counted.
- **The report** names the games it counted: "5.1% of the 514 NFL games from 2015 to 2026 that
  closed within 0.5 points of this game's spread of 7 ended with the underdog winning by exactly
  3." A line at the game's own spread keeps the sentence it had.
- **It takes no longer.** The past games for each own spread are chosen once. On a made-up slate
  of 16 games at 10 books with 80 alternate lines each, four promotions on single bets took 3.5
  seconds before and after, and the smart bets 0.6.

`scripts/alternate_pushes.py` has the check it was adopted on, over 3,268 games from 2015 to
2026, the playoffs included. Each season was held out in turn, with its chances counted from the
others, for every whole number from the favourite giving 14 to the underdog giving 14, no more
than 14 points from the game's own spread. The differences are in thousandths of log loss, below 0
where the game's own spread did better, with 95% ranges from drawing whole games again:

| Lines | Tried | Pushed | By the line's number | By the game's own | Difference |
|-------|-------|--------|----------------------|-------------------|------------|
| 1 point or more from the game's own spread | 71,937 | 2.67% | 3.41% | 2.65% | -1.93 (-2.52 to -1.33) |
| At it | 1,542 | 5.38% | 5.73% | 5.73% | 0 |
| Half a point from it | 3,341 | 4.67% | 4.82% | 4.75% | -1.39 (-2.89 to -0.02) |
| 1 to 3 points | 15,716 | 3.21% | 3.29% | 3.21% | +0.45 (-0.28 to +1.28) |
| 3.5 to 7 points | 24,473 | 3.02% | 3.52% | 2.92% | -1.52 (-2.58 to -0.42) |
| 7.5 points or more | 31,748 | 2.14% | 3.38% | 2.18% | -3.43 (-4.49 to -2.38) |
| The favourite gives points, 1 or more from it | 40,714 | 2.87% | 3.32% | 2.89% | -1.81 (-2.65 to -0.94) |
| The underdog gives points, 1 or more from it | 27,910 | 2.64% | 3.86% | 2.57% | -2.34 (-3.35 to -1.27) |
| A line of 0, 1 or more from it | 3,201 | 0.37% | 0.67% | 0.37% | +0.08 (-2.06 to +2.63) |

On the lines a point or more off, which the choice went by, it did better in 11 of the 12
seasons, and by the Brier score as well, by 0.19 thousandths (0.14 to 0.23). It gains most far
from the game's own spread, and nothing 1 to 3 points off, where the two give much the same
chances on average. Counting from at least 200, 300, 600 or 800 games gave the same answer, and
400 was kept.

**Totals were left as they are**, since going by the game's own total did no better. The same
check on 87,880 whole-number totals a point or more from the game's own, and at most 14, found
no difference: 2.56% landed, where the line's number gives 2.74% and the game's own total 2.56%,
the log loss is 0.119 either way (a difference of 0.00 thousandths, -0.41 to +0.40), the Brier
score differs by 0.01 (-0.03 to +0.01), and the game's own did better in 5 of the 12 seasons.

#### King of the Court

DraftKings' King of the Court was built as a kind of promotion, `king_of_the_court`, on
2026-12-31 ([#190](https://github.com/JustinGOrefice/SportsTools/issues/190)), once the owner had
copied its terms from the night of 2026-12-29:

- **The terms.** One single bet of $5 or more on an NBA player prop before its game, or a parlay
  on one player's props, with each leg at -200 or longer, in cash or DK Dollars. If its player has
  the night's most points, rebounds and assists, the customer gets a share of $1,000,000 in bonus
  bets, which expire in 7 days. A tie splits the pool into equal pools, one for each player tied.
  Cashing out or a void bet loses it. Nothing in them says that the bet has to win, or that a
  larger one earns more, so the stake is the smallest that qualifies. The copy stops at the eighth
  term, so a maximum bet or a rule on the split could follow it.
- **Who leads.** Each book's line on a player, with its margin out, gives a figure expected of
  him, and the books are averaged. He lands around it on a normal curve whose variance is 27.2 and
  2.05 more for each point of the figure: 10.4 points either way for a player expected to have 40.
  His chance of finishing above every other player of the night follows, with the players taken as
  independent (`promos/night_leader.py`).
- **Fitted and checked.** `scripts/night_leader.py` fits that variance on SportsDataverse's box
  scores (Data: SportsDataverse (sportsdataverse.org), CC BY 4.0), around each player's own recent
  average. Fitted on 2023-24 and 2024-25, it was checked on the 231 nights of two games or more
  from 2025-26 to 2026-12-30:

  | Chance given | Players | Expected to lead | Led | Standard errors |
  | --- | --- | --- | --- | --- |
  | Under 1% | 27,407 | 18.6 | 25.8 | +1.7 |
  | 1% to 2.5% | 1,378 | 22.3 | 25.5 | +0.7 |
  | 2.5% to 6% | 1,161 | 45.0 | 43.0 | -0.3 |
  | 6% to 10% | 416 | 31.7 | 27.2 | -0.8 |
  | 10% to 20% | 304 | 41.6 | 38.3 | -0.5 |
  | 20% to 30% | 127 | 31.3 | 36.5 | +1.1 |
  | 30% and up | 103 | 40.1 | 34.7 | -1.1 |

  A gamma curve was tried too and did worse on those nights. What is used is the fit on every
  season.
- **Who shares the pool.** [One public table](https://hedgecalc.com/king-of-the-court), read by
  hand once on 2026-12-31, lists what each backer was paid on eight nights of 2026-27, from $21 to
  about $11,600. The box scores agree with it on every leader, though not on one night's total, and
  nothing read confirms the amounts but two that search results quote within a dollar. On the six
  nights with one leader, the number who backed him went as his chance of leading to the power
  0.89 ± 0.17, where 1 is a crowd that backs players as often as they lead. Taken as 1, between
  55,000 and 182,000 people entered, about 85,000 on a typical night.
- **What follows.** Under such a crowd every player is worth the same on average, the pool over
  the people entered: $12.50 in bonus bets at 80,000, or $8.75 counted at 70%. So the play is the
  qualifying bet that gives the least away, and the report says that it is not a call on who will
  lead. It lists who could, with the share each is likely to pay.
- **What it does not show.** Past prop lines are paid data, so the chances from lines were not
  checked, only the spread and the sum over players. The check also knew who had played. A line
  should miss by less than a recent average does, so the favourites may lead a little more often
  than the report says. Six nights say little about the crowd, and nothing about players under 2.5%,
  who are left out. A night of three pools, as DraftKings has run, is not covered. A game already
  over is in no list that is free to read, so the report says that it cannot tell if one is
  missing. The Odds API's scores would show it, at 2 credits a read.
- **The first real read**, on the evening of 2026-12-31 for the two games of the next day, came
  too early: one book had lines in one game, and DraftKings had none. The report gave the chances
  of that game's players as if the other game were not on, and said that no bet fitted. It now
  names each game with no lines yet, as it says when games have started, gives the number of
  players counted in each of the others, and says when the promotion's own book has no line on
  anyone likely to lead. The same read had one book write "Jr" with a stop for one player and
  without for another, so a player is now written one way at every book, matched without stops,
  accents or suffixes, before anything is worked out. The chances matched 200,000 simulated
  nights to within 0.1 points.
- **The second real read**, on the evening of 2027-01-01 with five of that night's six games still
  to start, had DraftKings' lines on every player counted, and was the first to name a DraftKings
  bet from real prices. A check written apart from the tool, on the same answers, agreed: the
  chances matched 300,000 simulated nights to within 0.1 points, and the bet named was the
  cheapest that qualified on any of the likely leaders the report lists. The report said that the
  sixth game had started. The evening before, The Odds API had listed only two of the six games,
  so how many there are, what the read costs and when the first one starts are known only on the
  day. `promos --cost` says at no cost how many are still to start and what reading them costs. A
  star who is out has no line, and the report names nobody who is missing, so a well-known player
  not in it is worth looking up. Nothing found said that DraftKings ran the promotion that night,
  so this tested the tool and was not a real entry.

#### BetMGM

The tool recommended bets at FanDuel and DraftKings alone until the owner asked on 2027-01-01 to
start with BetMGM and look at other books later
([#519](https://github.com/JustinGOrefice/SportsTools/issues/519), which has the research on
every online book in Pennsylvania). Built that day, in two steps:

- **One list of books.** `odds/models.py` has it, as `OwnerBook`, `OWNER_BOOKS` and
  `BOOK_NAMES` (#521). `HEDGE_BOOKS` in `promos/models.py` and `NAMES` in `promos/sgp_plus.py`
  add something for each book, the web app's forms have a list of their own, and the notice
  under every page names the books. Tests hold all of these to the list. The bet log reads
  these and Fanatics (below) alone, so a book can be added and not taken out again while the log
  has a bet there.
- **Prices.** BetMGM was already one of the ten books a fair chance is averaged over, so nothing
  about the fair chance or the credits changes. The smart bets list its price when it is the
  best, or name it beside the best. Promotions entered at BetMGM are valued like any other,
  from its own prices.
- **No hedge.** A promotion at BetMGM gets none, and no hedge goes to BetMGM, because of its
  terms ("Sportsbook terms"). FanDuel's still go to DraftKings, and DraftKings' to FanDuel, so
  neither changes. Two BetMGM promotions can still have their plays on both sides of one game,
  since each is valued by itself. Each play then says so, and not to place both.
- **Markets.** `pa-markets.toml` lists for BetMGM every market that it has for either of the
  others, 60 in all, which adds no read. The owner found all 60 in the app on 2027-01-01, and each
  note says so.
- **Its prices are Pennsylvania's, as far as was checked.** The Odds API links BetMGM to its New
  Jersey site and does not promise Pennsylvania's prices. So the owner compared a few with the
  app on 2027-01-01, and they were the same.

#### Fanatics

The owner asked about Fanatics next, also on 2027-01-01. The Odds API has its prices on the paid
plans alone, from $30 a month. No free source was found that both says where its Fanatics prices
come from and has player props ([#519](https://github.com/JustinGOrefice/SportsTools/issues/519),
with the research in
[a comment](https://github.com/JustinGOrefice/SportsTools/issues/519#issuecomment-8289016659)).
So the owner chose what needs no prices from Fanatics, in two steps:

- **The bet log takes it** (#525). `LOG_BOOKS` in `odds/models.py` is the books whose prices are
  read, `OWNER_BOOKS`, and Fanatics. A bet at Fanatics counts in the results, the year's summary
  and the bankroll, and, once it is matched to its game, in `exposure` and the smart bets' stake
  limits. It gets no closing price and costs no credits, and `bets report` says how many such bets
  its closing-line value leaves out. The watch still follows its game when the game moves.
  No list has a bet at Fanatics, and the promotions file and `pa-markets.toml` refuse it.
- **A typed-in price check.** The owner types a bet and the price that an app shows, at any book
  the log takes, and gets the edge, the fair price and the stake against the other books' fair
  chance. It can judge a bet and cannot search for one. The command (#530) and its page in the web
  app (#531) were built on 2027-01-01 ("A price typed in" in Phase 6).

A version from before the first step cannot read a log with a bet at Fanatics in it, so the
server takes that step before the first such bet is logged, and does not go back past it after.

### Phase 6: Smart bets and tracking

- The fair price for a market is the consensus across books with the margin removed. Prices at
  the owner's books that beat it are listed with their estimated edge.
- Stakes use a fraction of the Kelly amount, capped by the bankroll rules below.
- A bet log takes manual entries and CSV imports. It reports return on investment and
  closing-line value, which shows whether picks beat the market long before the win-loss
  record means anything. The closing price is fetched shortly before kickoff, because The
  Odds API offers historical odds on paid plans only.
- Bankroll rules are set once: a budget, a maximum stake and a loss limit. The tool does not
  suggest stakes beyond them, and it links to 1-800-GAMBLER.
- A year-end summary of winnings and losses supports federal and Pennsylvania tax records. It
  reports totals from a complete bet log and does not calculate tax owed.

Most posted lines have a negative expected value, and the edges this phase finds are small
estimates. Promotions are the more reliable source of value, which is why Phase 5 comes first.

Built on 2026-12-10 in `src/sportstools/smart_bets/`, with `sportstools smart-bets` to
show it:

- The fair chance is the consensus the promotions use, from `odds/consensus.py`: up to ten
  books, the owner's own among them, each with its margin removed by the power method. A
  line counts only when at least four books price it.
- Each outcome is listed once, at whichever of the owner's books pays more, when its
  edge is 1% or more. The list is largest edge first, every price shows its age, and an
  edge of 5% or more carries a warning, because it usually means a price is out of date.
  Since 2027-01-02 ([#587](https://github.com/JustinGOrefice/SportsTools/issues/587)) a side
  that one market of a book has at two prices has no price there, as nothing says which is
  right: no bet, promotion or hedge is taken at either, and neither is kept as a close.
- A stake is a quarter of the Kelly amount. It is held to a `StakeLimits` of plain
  figures: a budget, a maximum stake and, when there is a loss limit, the room left
  before it. `smart_bets/rules.py` takes them from the bankroll rules and the bet log
  when the owner has a rules file, and `--bankroll` and `--max-stake` can then only lower
  them. Without a rules file the command takes the two flags, and since #468, below, counts
  the open bets in the log on their games. Bets on one game share one maximum stake, and the
  stakes of a list never pass the budget or the room before the loss limit. When the rules
  allow no stake, the prices are listed without one.
- The output says that the edges are small estimates and names 1-800-GAMBLER.

Since 2026-12-17 ([#80](https://github.com/JustinGOrefice/SportsTools/issues/80)):

- `--props` reads player props one game at a time, after the free list of games, and
  `--games` names the teams whose games are read. The command says what the read would
  cost first (`--cost`), and does not read props that could cost more than 20 credits
  unless `--max-credits` allows it, as `promos` does since #49. A prop's fair chance is
  the consensus where four books price both sides, and otherwise the one-sided estimate of
  Phase 5 (#50), with its warning. Props are read on the command line only; the web page
  reads the main markets, of the sport chosen there since #402, below.
- An NFL spread or total on a whole number can push. `smart_bets/pushes.py` takes the
  chance from nflverse's results: the share of games that landed on the line, among the
  games whose closing line was nearest to it, at least 400 of them, from the 2015 season
  on, when the extra point moved back to 15 yards. Since 2026-12-31 a spread goes by its
  game's own spread, the middle one of the books', and not only by its own number ("How often
  a spread or a total pushes" in Phase 5). On those seasons a spread of 3 landed
  on 3 in about 10% of some 430 games, a spread of 7 in about 7% and a spread of 10 in
  under 3%; totals landed on the line in about 3% to 5% of games. Before 2015 a spread of
  3 landed on 3 in about 8%, which is why those seasons are left out. Nothing is fitted:
  each chance is a count, and 400 games put a 5% chance within about 2 points, which
  moves an edge by less than a twentieth of itself. The push takes its share from both
  sides, so the edge is scaled by the chance of no push, and the fair price and the
  Kelly fraction are unchanged. A whole-number player prop can push too; its chance is
  not counted, and the list says the edge is a little high.

An open bet in the log once lowered the bankroll and the room before the loss limit, but
not the maximum stake on its own game, so the list could suggest a full stake on a game
the owner had already bet. Since 2026-12-12
([#71](https://github.com/JustinGOrefice/SportsTools/issues/71)) the owner's own money on
open bets counts toward each game's maximum stake, by the odds provider's id for the game,
which a bet logged with `--game` keeps. A bonus bet puts none of the owner's money on its
game, so it counts toward none, as it counts toward neither the bankroll nor the loss
limit. A bet logged in the owner's words with `--event` has no id and could be on any game:
the list names each such bet whose game is still to come in its sport, says that no game's
maximum stake counts it, and says that `--game` or `bets link` matches a bet to its game.
Matching the words to a game was the other choice, and it would guess. Without a rules file
the open bets count in the same way since #468, below.

A parlay has no id of its own unless it was logged with `--game`, so until 2026-12-23 one
whose legs were all matched, as the Promotions page logs a same-game parlay, counted on no
game, and the list said it was logged in the owner's own words. Now its cash stake counts
whole on each game among its matched legs, once however many legs are on the game. That is
the cautious choice and the exposure view's: losing any one leg loses the whole stake, and a
split between the games would let a later stake go higher. The budget and the loss limit
still count the stake once. A parlay with a leg not matched counts on the games it is matched
to, and the list names it apart from the bets that name no game and says what it counts
toward, whatever kickoff it was logged with, since a leg can be on a later game. A parlay
logged in the owner's words with no leg matched names no game, so it is named with the other
bets logged that way, and the list says that `bets leg` matches a parlay's leg. It too is
named whatever kickoff it was logged with: at first it was dropped once that kickoff passed,
as a bet on one game is.

Until 2026-12-31 a bankroll left under the maximum stake lowered that maximum too. The money on
open bets is out of the bankroll left already, so it came off its game's room twice, and the next
bet on the game got too small a stake or none
([#417](https://github.com/JustinGOrefice/SportsTools/issues/417)). Now only the rules,
or a lower `--max-stake` for one run, set the maximum for a bet and for a game, and the bankroll
left holds the whole list by its own limit. The list names that maximum, which can be more than
the bankroll left.

The Smart bets page shows the list's notes as `smart-bets` prints them, so it names `--game`,
`bets link` and `bets leg` where the Bets page has Match to its game and Match leg. Naming
the forms there is left out: Match to its game is offered only to a bet that matching gives
a closing price, while `bets link` matches a bet that is not a parlay whatever its market,
such as one logged under a first-half total, and the list then counts it on its game.

Until 2026-12-31 that page read the NFL alone, and a bet on it had to be typed in again
under Add a bet. Since then ([#402](https://github.com/JustinGOrefice/SportsTools/issues/402))
the owner can choose the NFL, the NBA, the NHL, college football or college basketball there,
each offered only while the Pennsylvania markets list has a main market for it. The page opens
on the NFL, each sport shows its own prices and cost, and choosing one reads nothing. Under
each bet, **Log this bet** works as on the Promotions page: the service works the list out
again from the prices it keeps, so a bet no longer listed, or in the log already, is not
logged. A bet in the log gets no new stake on the page, so what the bankroll rules leave goes
to the bets not placed yet. The chance of a push has been counted for the NFL only, and the list
says so for the other sports. It is tested with made-up prices, and has not been run against
real ones for a sport other than the NFL.

`smart-bets` gave such a bet a new stake until
[#415](https://github.com/JustinGOrefice/SportsTools/issues/415). It now looks for its bets in
the log by the page's own check, player props included. It is tested with made-up prices and
bets.

With `--bankroll` and no rules file, only the money on a bet that was itself on the list counted
on its game until [#468](https://github.com/JustinGOrefice/SportsTools/issues/468), so a game could
be taken past its maximum stake by a bet the log had and the list did not. The owner settled on
2027-01-01 that every open bet counts, by the same path as with the rules, and the list names
the ones it cannot count. The budget itself stays as it is given: it is what the owner says he
has now, so the money on open bets is not taken off it, and there is no loss limit. Without rules
a log that cannot be read was also taken as empty, and nothing said so. Now the list says that it
was made without the log, why, and what that means for it, and so do the Smart bets page, the
Promotions page and its check of a same-game parlay's price. Those pages leave out where the log
is on the server. With rules the command or the page stops with the reason, as before. A log's
history that cannot be read stops no list, with rules or without: each bet is still known by the
note it has now and counted on its game, and the next bet logged is refused with the reason. But
a bet whose note was added later can then be listed as new. `smart-bets` and the Smart bets page
say so, and why, when a bet they list may be one.

`smart-bets` was run against real prices on 2026-12-11, with the owner's bankroll rules
set. No price at either book beat the fair price by 1% or more, across the games listed,
which the report calls the usual result. It cost no credits, because the prices `promos`
had read a minute before were reused. So a stake sized by the rules has still only been
seen against synthetic prices: that waits for a day when a price does beat the fair one.

**A price typed in.** `sportstools bets check` judges one price that the owner reads in an app and
types in, at any book the log takes. It was built on 2027-01-01 (#530) for Fanatics, whose prices
the tool does not read ([#519](https://github.com/JustinGOrefice/SportsTools/issues/519)).
`smart_bets/typed_price.py` judges it and `smart_bets/typed_report.py` words the answer. The fair
chance is the smart bets' consensus at exactly that number, without the book the price is at. The
smallest edge that gets a stake, the edge that gets a warning and the stake itself are the smart
bets' own. The owner settled four things that day:

- **Four other books** have to price the line before a stake is given, not counting the one the
  bet is at. The smart bets ask for four with that one counted. With fewer, the fair price and the
  edge are shown as rough, with no stake.
- **A second credit**, for the lines at other numbers, is spent on a spread or a total unless every
  other book has the number as its main line, since to count only the books that do leans the
  answer their way. On a player prop it is spent only when fewer than four other books have the
  number, since most books show a player's other lines with the over alone, and such an estimate is
  rougher. So a check costs 2 credits at most.
- **An under** that too few books price is judged by the over at the same number, as what it leaves
  of 100%, and the answer says so.
- **The Pennsylvania markets list** does not stop a check at FanDuel, DraftKings or BetMGM, as it
  stops a boosted price. The owner has the price on the screen, so the answer only says that the
  list does not have the market, and to make sure that the app is showing Pennsylvania's.

The bet is logged in the market its own book shows the number in, or as an alternate line when that
book's main line was read at another number: as the main line it would close against that other
number. Futures, parlays, a draw, boosts and bonus bets are not checked. Its tests use
made-up prices. The owner checked real ones on 2027-01-01, and each player prop among them had at
least four other books on the free plan.

The web app's Check a price page does the same with a form (#531). `api/price_check.py` says which
boxes each market needs and names them in a refusal, and the answer is the command's own lines. The
price is sent as typed, so a sign left out is asked for there too. The bet goes back whole to be
logged, and its game is found by its id in the free list of games, so it can be logged long after
its prices are gone: after the start, as placed when it was checked.

The bet log was built on 2026-12-10 in `src/sportstools/bets/`, with `sportstools bets`
to keep it:

- The log is `bets.csv`, which git ignores; `bets.example.csv` holds made-up bets. Bets are
  added one at a time or imported from a CSV file, and settled by hand. Nothing reads a
  sportsbook account.
- `bets close` reads the closing price at the owner's own book for open bets about to kick
  off, and the consensus fair chance at that moment. `bets report` gives the return on
  settled bets and how the prices taken compare with the close.
- The bankroll rules are a budget, a maximum stake and a loss limit for a week, a month or
  a year, in `bankroll.toml`, which git ignores. `bets/bankroll.py` works out where the
  bankroll stands from the log and cuts a stake down to what the rules allow. The output
  names 1-800-GAMBLER and the Gaming Control Board's help page.
- `bets summary` gives a year's winnings, losses and net, overall and by book. It
  calculates no tax.

The tax records the log supports were read on 2026-12-10, for the Phase 6 checks in
[#11](https://github.com/JustinGOrefice/SportsTools/issues/11). The IRS says all gambling
winnings are reportable and that losses can be deducted only by a taxpayer who itemizes,
keeps "an accurate diary or similar record" and does not claim more than the winnings;
Publication 529 adds that from 2026 the deduction is limited to 90% of losses, and that
the record should show the date and type of each wager, where it was made and the amount
won or lost, backed by statements from the establishment. Pennsylvania taxes a resident's
winnings from every source, lets the cost of wagers be deducted from winnings of the same
year, and asks for detailed records of those costs. The log holds each of those fields.
None of this is tax advice, and the books' own statements remain the supporting proof.

Props, parlays and bets in the owner's own words get a closing price since
[#78](https://github.com/JustinGOrefice/SportsTools/issues/78). A prop on a looked-up game,
with its player and line, is read with `bets close --props`, one game at a time on the
provider's per-game call, which costs up to a credit for each prop market on the game, so
the command says what the props it left could cost before any is read. A bet logged with
`--event` is matched to its game later with `bets link`, which costs nothing. A parlay keeps
its number of legs in `leg_count` and the legs matched with `bets leg` in a `legs` column,
as a JSON list in one cell, and each leg's close is read before its own game. The parlay's
closing price is the product of its legs' closing prices at its book, and the same for the
fair chance, which assumes the legs are independent; a same-game parlay, whose legs are
not, gets none, and nor does one where a leg's line moved.

Since 2026-12-28 every leg of a parlay typed in can be matched, as an SGP+ or SGPx needs:

- Match leg stays under an open parlay until every leg is in, where it used to go once two
  legs were on one game or a leg's game had started unread. What the log says of such a
  parlay counts the legs left. No closing price is read for one, as before (`targets` and
  `capturable` in `bets/closing.py`).
- `bets leg --sport` and the form's Sport look a leg's game up in another sport than the
  parlay's. The leg keeps its sport only when it differs, as one logged from the Promotions
  page does.
- A leg the parlay has already is refused, as when the form is sent again after its answer was
  lost: the parlay would have filled up with one leg twice, and a leg can't be taken out. It is
  known by its game, market, side, player and line, in the main market or the alternate one.
  Since 2027-01-02 a suffix in the player's name counts too, so a parlay can have the same leg on
  a father and on his son (#559).

`bets link` and `bets leg` refused a game they could not match in `bets add`'s words, which
told the owner to log the bet with `--event` or to give `--placed`, neither of which they
take ([#156](https://github.com/JustinGOrefice/SportsTools/issues/156)). Since 2026-12-20
they say what becomes of the bet: one in the owner's own words stays so, without a closing
price, and a leg goes unmatched, which leaves its parlay without one. A bet placed earlier
than the log says was corrected in the log's `placed` column, since neither command changes
it, and since 2026-12-23 is corrected with `bets edit` or Correct bet.

A prop matched to its game but logged without its player was told to add `--player` and
`--pick`, which no command took for a bet in the log, since `bets link` refuses one matched
already ([#157](https://github.com/JustinGOrefice/SportsTools/issues/157)). Since
2026-12-20 the line names `sportstools bets player N NAME`, which gives the prop its player
from either the command line or the page. It asks about the side only when the pick is not
over or under, and pointed to the log's `selection` column for it, as with `placed`, until
`bets edit` could correct both. An over or under in a market named as a player prop's, such
as `player_pass_yds`, is refused without its line even before its player is named, since no
command added the line later. A prop whose market is not the provider's key is told so by
the field it was typed in: `--market` on the command line, Market name on the Bets page.

A parlay could be given a player of its own, with `bets add --player` or `bets player`, and
then read as if the bet were on him
([#171](https://github.com/JustinGOrefice/SportsTools/issues/171)). Since 2026-12-20 the
bet's own checks refuse one, as they refuse a player on a moneyline, a spread or a total:
each leg names its player as it is matched. The owner chose to refuse it everywhere, so a
log that already holds such a row stops loading at that line until its `player` cell is
cleared, as with any other row the checks refuse.

Odds as short as -1e18, which the log took, give a price that a float rounds to 1, which the
edge and a bonus bet's worth refuse. A bet at them with a closing fair chance stopped `bets
list`, `bets report` and the Bets page, and a settled bonus bet at them stopped `bets report`
even without one. Such odds now get the smallest price above 1 that a float holds
(`odds/maths.py`), so every one of those reads them.

The log still took any odds of +100 or more, or -100 or less, however extreme. On
2026-12-24 the owner was asked whether it should refuse odds that must be typos. They were
told that a bet at such odds now shows like any other, that a long parlay can really pay more
than +100,000, so a limit could refuse a real bet, and that a limit would not catch the
likelier typo of a wrong digit, such as -1100 for -110. Claude recommended leaving it as it
was. The owner answered "A": refuse odds past a limit, such as -100,000 or +100,000,
everywhere a bet is entered. So odds past -100,000 or +100,000 (`LONGEST_ODDS` in
`bets/models.py`) are refused by `bets add`, `bets edit` and `bets import`, and on the web app
by Add a bet, Correct bet and the Promotions page's forms that log a bet. Those forms go
through `add_bet` or `correct_bet`, as `bets add` and `bets edit` do, and `bets import` holds
each row to the limit as the file is read (`read_import` in `bets/log.py`). The refusal gives
the limit and says that such odds are taken to be a typo. `bets leg` and Match leg take no
odds. The rest is Claude's choice, not the owner's:

- The limit is the -100,000 and +100,000 the option gave as an example. Odds of exactly
  either are taken.
- A bet already in the log past the limit still loads and shows: the log's own rows, and the
  rows of its history, are not held to it. A correction of anything else keeps its odds, and
  so does one that gives them again as they are, so only odds typed in or changed are
  refused.
- A file to import is held to the limit in its closing odds as well, the bet's and its legs',
  since they are typed as its odds are. A row past it is refused at its line, with the whole
  file, as any row the checks refuse is, even when the log holds that bet already.
- A closing price read from The Odds API is not held to it, since it is not typed. Nor is a
  same-game parlay's price checked with `promos --same-game` or on the Promotions page, until
  it is logged.
- A bet the Promotions page recommends is held to it when it is logged, at the price the
  page gave as well as at one typed in, since Log this bet is one of the web forms.

The page could then recommend a bet past the limit, which neither Log this bet nor `bets add`
would take: a parlay of eleven legs at -110 each is about +123,000, a parlay boost or parlay
insurance can ask for any number of legs, with no longest odds unless the promotion gives
`max_odds`, and a boosted price can be entered at any odds. Told so on 2026-12-25, with the
choices of an override for a real bet, taking the page's own price, or leaving such bets out,
the owner chose to leave them out. How is Claude's: the optimizer holds a parlay to +100,000
as to a promotion's own `max_odds`, and finds the best parlay inside it; it offers no leg, no
hedge and no boosted price past either limit; and a parlay promotion whose every parlay of the
legs it asks for pays more, or a boosted price past the limit, says so in place of "No current
market fits". A real bet past the limit that the owner places on their own still cannot be
logged.

Closing prices are read near each kickoff without the owner since 2026-12-18
([#6](https://github.com/JustinGOrefice/SportsTools/issues/6),
[#78](https://github.com/JustinGOrefice/SportsTools/issues/78)). `bets close --watch`, in
`bets/watch.py`, keeps running where the log is: on the owner's computer at first, and on
the server since 2026-12-21
([#183](https://github.com/JustinGOrefice/SportsTools/issues/183)). A job in GitHub
Actions could not read a log that git ignores, and a public repository's scheduled runs would
show what they printed. It reads the log every five minutes, sleeps until ten minutes before the
next game an open bet or leg is on, reads every game kicking off then in one call and keeps
the prices in the log as it stands after the read, so a bet added meanwhile is kept. Each
game is read once, and a price already read within those ten minutes is not read again. A
read is a fresh one, never a price kept from the last ten minutes. One that fails, or whose
prices can't be written to the log, is tried again a minute later, once; a used-up quota or a
wrong key is not tried again. Props are
read only with `--props`.

The cost is one credit for each of the three main markets the open bets are on, for each
kickoff time that has an open bet. A week with moneylines and spreads in three NFL windows
costs 6 credits; an open bet on all three markets in each of the seven windows of a late
season week costs 21, against the free plan's 500 a month. Each prop market on a game adds
up to a credit with `--props`.

The ten minutes are a judgment, not a fit: nearer kickoff is nearer the true close, but
leaves less time to try a failed read again, and games can start a minute or two early.
Measuring how much prices move in the last hour needs past prices, which The Odds API sells
on paid plans only, so `--lead` changes it.

A game moved to another time after its bet was logged used to keep its old kickoff in the
log, and be read at the wrong time: hours early and then never again for a game moved
later, and not at all for one moved earlier, since a game that has kicked off is not read.
The NFL sets week 18's times only after week 17 and can move late-season games, so now each
time the watch looks at the log while a bet or leg waits for its read, it reads The Odds
API's list of games too, which is free. A game listed at another time gets its new kickoff
in the log, written under the lock with the log read again as `keep_closes` does, so a bet
settled meanwhile is left alone; then the watch reads it before the new time. One moved
earlier that has kicked off by then is not read. The new kickoff is written to the log,
not kept only in the watch, because the log's kickoff is what everything else goes by:
`bets close`'s hour, a parlay's leg that started without a close, the report's minutes
before kickoff, and the watch after a restart. While the list can't be read, the log's
kickoffs stand.

A game moved later that the watch did not see before its old kickoff, because it was
stopped or asleep or the list could not be read, would otherwise wait on a kickoff already
past: never read, and a parlay with that leg would look as if a leg had started without a
close. So for a day after a kickoff in the log passes with no price read near it, the
watch still looks for the game in the list, and moves it only when that brings it back to
be read: not a leg of a parlay whose other game did start without a close. A day covers a
game moved later the same day or to the next, and the list is free. A game delayed after
its price was read near the old kickoff keeps that read.

Until 2026-12-31 only the bets a closing price is read for were followed, so a same-game
parlay kept its old day when its game moved, and the exposure view, which finds a game by its
teams and its day, listed it under no game
([#400](https://github.com/JustinGOrefice/SportsTools/issues/400)). Now every open bet and leg
matched to a game is followed: those of a same-game parlay, an SGP+ or an SGPx, those in a
market no close is read for, and those of a parlay that another leg's game, started unread,
left without one. Which prices are read, and when, did not change, and futures are left out,
since they are on no game. One whose kickoff in the log has passed moves only to a time still
to come, because a game under way can be listed a few minutes off the time it was set for. A
parlay listed at its first leg's kickoff moves with it once every leg is in.

A profit boost has been
recorded when a bet is logged since [#72](https://github.com/JustinGOrefice/SportsTools/issues/72):
`bets add --boost` and `--boost-cap` keep it beside the listed odds, the to-win counts it,
a won bet settles at the boosted payout without `--payout`, and closing-line value compares
the price before the boost with the close, with the boost's worth shown apart.

What the owner's bonus bets returned, and what they were worth at the close, are in
`bets report` since 2026-12-21, toward replacing the 70% a bonus bet counts at in the
promotions ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)):

- `bets/bonus.py` counts a bonus bet once it is won, lost or cashed out. A push or a void
  comes back as a bonus bet, so counting it would count the same bonus bet twice.
- The report's Bonus bets section gives what they paid back in cash as a share of their
  face value, and what they were worth at the closing fair chance: what a win pays, boost
  included, times that chance, for each one whose close is on the line taken. A parlay's
  chance is its legs' chances multiplied, as for its closing price.
- Each figure says how many bets it rests on, with a ± of about two standard errors, as the
  backtest's margins are. What they returned takes its margin from how far a win or a loss
  moves each bet, at the closing fair chance or, without one, the chance its price
  implies. A bonus bet at +400 returns nothing or four times its face, so that figure
  takes hundreds of bets. The worth at the close takes its margin from how the bets'
  worths spread, and settles in a few dozen.
- It counts the ones with no worth at the close and says why: logged without what a
  closing price takes, no closing price, the line moved, or no fair chance read. A bonus
  bet logged in the owner's own words gets no close, and nor does one on its game in a
  market that has none, such as a first-half line, or without its line, so the section
  says what a closing price takes. A parlay whose leg's line moved is counted as moved,
  as its bet's line says.

The section changes nothing yet: the promotions keep the 70%, as the owner chose on
2026-12-23, until enough bonus bets are in. On 2026-12-28 the owner settled what enough is: at
least 20 settled bonus bets that have a worth at the close, with a margin on that worth of 5
points of face value or less. The margin is one standard error, as they chose on 2026-12-26,
so it shows as about ±10 in the section, which gives about two. Claude suggested both numbers:
at 5 points the worth of a $50 bonus bet is off by $2.50 or less about two times in three, and
a few bets that are alike can look precise by chance. Nothing in the tool checks for this yet.

Bonus bets are left out of
the closing-line value's average edge at the closing fair chance. It was built that way on
2026-12-21, and the owner chose on 2026-12-23 to keep it. That edge is the expected profit
on a stake of the owner's own money, and a bonus bet's win pays without its stake, so it
misstates one: it understates it. The owner was first asked on the opposite premise, that
counting a bonus bet like a cash bet would make the edge look better. Asked again the same
evening, told that it would make it look worse (+400 at a 19% fair chance reads -5% though
it is worth 76% of its face value), they chose again to leave bonus bets out. A bonus bet's
price is still compared with the close like any other bet's, and the closing-line value
says how many bonus bets the edge leaves out, or that there is no edge to give when only
bonus bets have a closing fair chance.

Each bonus bet's own closing line still gave a cash bet's edge, so one at +400 with a 19%
fair chance at the close read as "an edge of -5.0%" though it was worth 76% of its face
value. Since 2026-12-23 that line gives the worth in the edge's place, boost included, from
the same sum as the Bonus bets section (`worth` in `bets/bonus.py`). A boost on a bonus bet
is a share of what a win pays without the stake, so a 50% boost with no cap pays 50% more,
both on the bet's own line and in the report's average of what the boosts paid.

The owner logged a first real bet on 2026-12-11 and set their bankroll rules the same day.
The bet was a player prop in a sport other than the NFL, found with the free game lookup
under `--sport`, which is the first use of the log outside the NFL. `bets list`, `bets report` and
`bets bankroll` read it, and the bankroll held the open stake back from the budget and
from the room before the loss limit. No figure from the log is recorded here. Two things
came of it:

- The first attempt left out `--sport`, and the lookup, which defaults to the NFL, said
  that no listed game had the team. The [Betting guide's bet-log example](wiki/Betting.md#bet-log)
  was an NFL bet and did not say that another sport needs the option, or that a prop's pick
  should name the player. It
  says both now.
- With only a prop open, `bets report` still said to run `bets close` to read closing
  prices, which no bet in the log could be given. The report now says that when no open
  bet can have one, and what kind of bet can.

The owner settled that bet on the night of 2026-12-11. It had won with a profit boost,
so it was settled with `--payout` at what the book paid, and the report, the bankroll and
the year's record all took in the boosted win.

Still to do: read a closing price for a moneyline, a spread or a total.

### Phase 7: Model quality

- A backtest harness replays past seasons from nflverse data.
- Calibration charts and scores for the confidence figures are shown in the app.
- An in-house projection model blends usage (snaps, targets, carries), matchup, team totals
  implied by betting lines and player prop lines, and is kept only if it beats the Phase 2
  source in the backtest.

Built on 2026-12-10 in `src/sportstools/backtest/`, with `sportstools backtest` to show
it:

- The replay walks forward. Each finished week is projected from only the results before
  it, with the data cut to that season and the one before, which is what the weekly
  commands load. Only players who went on to play are graded.
- The start/sit calls come from the lineup code itself. Each week the best-projected
  players at each position are dealt into made-up leagues, `advise` runs on every team,
  and each call's confidence is graded against the points the two players scored. A tie
  counts as half right.
- The calls are grouped into bands by stated confidence, each with the share that was
  right, a margin that counts a week as one unit, and a verdict: in line, too confident,
  too cautious or too few weeks to say. Beside them are the Brier score, the log loss and
  the one multiplier on every spread that would have fitted the calls best.
- Calls between two players in the same game are scored apart from the rest. The link
  between two such players is also measured directly, from every two rostered players in
  one game who could meet in a call: the correlation between their misses, with a margin
  that counts a week as one unit, for teammates and for opponents too. The line says
  whether the link the calls use fits, and names the setting that would fit best. That
  is the test of the independence assumption that Phase 2 left open.
- The projections are scored by position: bias, typical miss, and how often a result fell
  inside one spread and two.
- The results print as text, and `--html` writes one page with a calibration chart that
  loads nothing from the internet. The library takes any projection source, so a new
  model can be scored beside the baseline.

Since 2026-12-11 the web app's Backtest page shows the last run with its calibration
chart and tables (Phase 4).

Left out so far: grading calls on injured players and late scratches, because nflverse's
results only list who played (the usage model's replay has read each week's injury report
as it stood before kickoff since 2026-12-17,
[#79](https://github.com/JustinGOrefice/SportsTools/issues/79)); and the owner's real
rosters. The in-house model is described at the end of this phase. Each replayed game
uses the betting line as it stood near kickoff, where the weekly commands see an earlier
one.

The owner ran it on 2026-12-10 over the 2025 and 2026 seasons. The calls fitted best with
every spread 6% wider, and the owner asked for that to be applied:

- `SPREAD_SCALE` in `src/sportstools/projections/spread.py` is 1.06 (it is now
  `BASELINE_SPREAD_SCALE`, the baseline's own setting). Every spread is the
  typical past miss times that setting, so the +/- figures and the confidence in the
  weekly commands hold it.
- The backtest grades the spreads with the setting in them. Its best-fitting spread is
  measured against the applied one, and the same line names the setting that would fit
  best and the range around it. A setting should move only when it falls outside
  that range on a run over many seasons.

In that run the calls between two players in the same game were right more often than
stated, by more than the margin, and the owner asked for them to be fixed. The cause was
looked for before any figure was fitted, on 2026-12-10, over the same two seasons:

- The gap came from the teams that run happened to deal. Same-game calls are few, and with
  other seeds, or with 60 leagues a week in place of 5, they came out in line.
- The misses of two players in one game had nothing in common: a link of 0.00, give or
  take 0.01, across about 17,000 pairs who could meet in one call. Teammates came out at
  -0.03 and opponents at +0.03, which moves no call by as much as half a point. A link
  near 0.3 would have been needed to explain the gap.
- So no call moved. `SAME_GAME_LINK` in `src/sportstools/lineup/confidence.py` is the
  named setting for the link, and it is 0. The weekly commands and the backtest both use
  it for two players in the same game, and for no one else.
- The backtest now reports the measured link beside the same-game calls, and says when
  the link is not why those calls are outside their margin. The measured link is the
  figure to put in `SAME_GAME_LINK` after a later run.

The owner ran it again with 60 leagues a week. The setting that fitted best read 1.08
where 1.06 is in use, and the calls stated above 90% were right 84% of the time. The owner
asked for both to be fixed and whether the fit rests on a large enough sample. Both were
looked into on 2026-12-11 with the backtest's code, on nflverse's results for the 2016 to
2026 seasons under half-point scoring, before any figure was moved:

- The fit rests on weeks, not calls. The 2025 and 2026 seasons are 31 finished weeks, and
  more made-up leagues deal the same weeks again. On those weeks the setting that fits
  best lands between 1.04 and 1.10 as the teams dealt change, and anything from about 0.98
  to 1.17 fits about as well. So 1.06 against 1.08 is chance.
- Over all eleven seasons, 188 weeks, the setting that fits best is 1.07 with 20 leagues a
  week and 1.08 with 60, and 1.02 to 1.12 fit about as well. The nine seasons the setting
  was not fitted on give the same. Single seasons range from 0.99 to 1.26. So
  `SPREAD_SCALE` stays at 1.06: the sample supports no other figure.
- The calls stated above 90% are too confident over the eleven seasons too: stated 92%,
  right 88%, a gap of 4 points with a margin of 4. Those calls are few. With 20 leagues a
  week they come from about 230 starters, each counted once a week, over eleven seasons,
  and from about 60 over the last two, where the margin is 10 points.
- The cause is the projected gap, not the spread. In those calls the starter was projected
  16.2 points ahead and finished 13.8 ahead: he scored 2.3 points below his projection,
  and the other player 0.2 above his. In the calls stated at 80% to 90% the starter fell
  1.2 short. The misses are the right size for their spreads, and a curve with heavier
  tails or a finer grouping of the small projections left the bands where they were.
- So no setting moved. The projections of the best-projected players run high, and a
  wider spread only offsets that on average. That is a matter for the projection model
  in this phase, which should be scored on it.
- The backtest now gives the range of spreads that fit the weeks replayed about as well
  as the best one, and says when that range is wide because the weeks are few. A new line
  compares the projected gap of the calls stated at 80% or more with the gap the players
  finished with, and says when the gaps were projected too wide. The notes say that the
  figures rest on weeks, and that more seasons narrow a margin where more leagues hardly
  do.

The reports used to say that their figures had not been checked. At the owner's request
they now say what the backtest checks and what it does not, and they hold no results
from any run:

- `projections` and `start-sit` say that the figures are estimates and that
  `sportstools backtest` checks them against past seasons, counting only players who
  went on to play, with each game's betting line as it stood near kickoff. `start-sit`
  adds that the leagues are made up and are not the owner's rosters.
- `waivers` says that the backtest checks the projections behind its figures, but not
  the waiver percentages or the bids.

The in-house model was built on 2026-12-11, in `src/sportstools/projections/model.py`, as
a second source behind the interface the baseline uses:

- It projects a player's chances and what he does with each one separately. His usage is
  his share of his team's pass attempts, carries and targets, weighted towards his latest
  games, blended with his share of the offence's snaps, times the volume expected from
  his team. His completions, yards and touchdowns for each chance are pulled towards the
  average for his position, touchdowns hardest.
- Yards are scaled by what the opposing defence has allowed for each chance, and yards
  and touchdowns by the points the betting lines expect from his team, each by no more
  than 20%. The result is blended four parts to one with the baseline, which also
  supplies kickers and the statistics the model leaves alone.
- The data is nflverse's: the player statistics and schedules the baseline already reads,
  and its snap counts, which start in 2013 and are matched through nflverse's own table
  of players. Both are in the table of sources under "Phase 0 findings". No dependency
  was added.
- The baseline stayed the default at first. `SPORTSTOOLS_PROJECTIONS=model`, or
  `--source model` on `projections`, `start-sit`, `waivers`, `matchups`, `playoffs`,
  `exposure`, `review` and `backtest`, selected the model, and the start/sit report then
  says which source its projections came from.
- `sportstools backtest --compare` replays the same weeks with both sources and scores
  them on the same players: typical miss, average miss and bias by position, and the
  points scored by the lineups each source picks from the same made-up rosters. Each
  margin is on the difference between the two, with a week as one unit. Its result line
  says the model beat the baseline only when its typical miss is smaller by more than the
  margin and its lineups do not score fewer points by more than theirs.

The weeks graded were held out. The model's settings were fitted on the 2013 to 2019
seasons under half-point scoring, and nothing was fitted or changed after the later
seasons were looked at. The comparison was then run once on the 2020 to 2026 seasons,
on 2026-12-11, with the repository's code on nflverse's public results. That run was made
outside the owner's PC, with stand-in ids in place of DynastyProcess's table, and uses
none of the owner's leagues:

- Across 120 finished weeks and 42,411 projections made by both sources, the typical miss
  for players either source projected for 5 points or more went from 6.55 points to 6.47:
  0.08 closer, with a margin of 0.02. The average miss went from 5.07 to 5.02.
- Every modelled position was closer by more than its margin: quarterbacks by 0.12,
  running backs by 0.08, receivers by 0.08 and tight ends by 0.10. Kickers are the
  baseline's, so they are the same.
- Lineups picked by the model scored 96.18 points against 95.51 for the baseline's, on
  7,200 made-up rosters: 0.67 more, with a margin of 0.28. The two picked different
  starters on 68% of the rosters. The best lineup there was, picked with the results in
  hand, scored 113.40.
- No points and a full point for each reception gave the same answer: 0.08 closer both
  ways, and lineups ahead by 0.92 and 0.78.
- On the seasons it was fitted on, the model was 0.10 closer, so the held-out seasons
  kept most of the gain.
- The gaps behind the confident calls held up. In the model's calls stated at 80% or
  more, the starter was projected 10.6 points ahead and finished 10.2 ahead, inside the
  margin of 0.7. The baseline's were projected 11.0 ahead and finished 9.5 ahead on the
  same weeks. That is the fault the earlier run left to this model.
- The model's calls came out a little too cautious with the spread setting fitted for
  the baseline: stated 61.4%, right 62.5%. The setting that fitted them best was 0.99,
  with 0.95 to 1.04 about as good, where `SPREAD_SCALE` is 1.06.
- The share of start/sit calls that were right did not rise: 62.5% of the model's calls
  against 62.7% of the baseline's, with Brier scores of 0.226 and 0.225. Each source is
  graded there on leagues dealt from its own rankings, so those are not the same calls.
  The gain shows in the projections and in the points the lineups scored.

So the model beat the Phase 2 source on the held-out seasons, by a margin that is real
and small: about one part in a hundred of the typical miss, and two thirds of a point a
lineup each week. Switching the default to it is the owner's decision. If it becomes the
default, `SPREAD_SCALE` should be fitted again for it, on many seasons.

On 2026-12-17 the owner chose to make the usage model the default, with its spread setting
fitted again in the same change
([#9](https://github.com/JustinGOrefice/SportsTools/issues/9)):

- `DEFAULT_SOURCE` in `src/sportstools/projections/sources.py` is the model, so the weekly
  commands, `review`, `backtest` and the web app's service use it unless
  `SPORTSTOOLS_PROJECTIONS=baseline` or `--source baseline` says otherwise.
- Each source now carries its own spread setting. `SPREAD_SCALE` became
  `BASELINE_SPREAD_SCALE`, still 1.06, and the model has `MODEL_SPREAD_SCALE`. The
  backtest's setup line and spread line name the setting of the source replayed.
- The fit was run on nflverse's public results for the 2012 to 2026 seasons, with the
  2012 season used only as history, under half-point scoring, with stand-in ids in place
  of DynastyProcess's table and none of the owner's leagues. Each season was replayed with
  the model at the old 1.06 and graded with the default lineup, 12 teams and seed 1.
- Over the 2013 to 2026 seasons, 240 weeks, the setting that fitted best was 0.99 with 20
  leagues a week and 1.00 with 60, with 0.96 to 1.03 fitting about as well. That range
  leaves out 1.06. The 2020 to 2026 seasons alone, 121 weeks the model was not fitted on,
  gave 0.98 and 0.99, the 2016 to 2026 seasons 0.98 and 0.99, and the 2013 to 2019
  seasons 1.01 and 1.00. Single seasons ranged from 0.93 to 1.14, which is why the fit
  rests on all of them. So `MODEL_SPREAD_SCALE` is 0.99.
- Replayed again with 0.99 in place, the 2013 to 2026 calls stated 62.3% and were right
  62.5% of the time, inside the margin of 0.4 points. The calls stated above 90% on the
  2020 to 2026 seasons were still too confident: stated 92.1%, right 86.7%, across 562
  calls, with a margin of 5.4. In the calls stated at 80% or more the starter was
  projected 10.0 points ahead and finished 9.7 ahead, so the projected gaps held up.
- Player prop lines are left for later, as the owner asked.

Left out of the model:

- Player prop lines. The roadmap names them. The free plan returns them one game at a time,
  as Phase 5 found on 2026-12-11, but the backtest would need past prop lines, which are
  historical odds and on paid plans only. Reading them every day is also one of the points
  where "Decisions" moves the odds data off its free plan. Both are the owner's decision.
- Injuries, until 2026-12-17. The section below adds them.
- Each replayed game uses the betting line as it stood near kickoff, as the baseline's
  replay does. The model leans on that line a little more than the baseline, so the
  earlier line the weekly commands see may give back some of the gain.

The owner ran `start-sit --source model` against their leagues on 2026-12-11, for a week
still to be played. It and the baseline differed on several starters. Which was right is
not known until the games are played, and one week would not settle it.

The two confidence settings were checked under no points and a full point for each
reception on 2026-12-17
([#31](https://github.com/JustinGOrefice/SportsTools/issues/31)). Until then both rested
on half-point scoring only. The typical miss behind each spread is measured under each
league's own scoring, so only the spread settings and `SAME_GAME_LINK` needed the check:

- The runs used `sportstools backtest --ppr 0`, `--ppr 0.5` and `--ppr 1` on nflverse's
  public results for the 2013 to 2026 seasons, 240 weeks, with the 2012 season used only
  as history. Each source was replayed with its own setting in place, with the default
  lineup, 12 teams, 20 made-up leagues a week and seed 1. The run was made outside the
  owner's PC, with stand-in ids in place of DynastyProcess's table, and uses none of the
  owner's leagues.
- The usage model, at 0.99, fitted best at 0.98 with no points for a reception, 0.99 with
  half a point and 1.02 with a full point. The ranges that fitted about as well were 0.95
  to 1.02, 0.96 to 1.03 and 0.99 to 1.06, and each holds 0.99. With 60 leagues a week the
  no-point and full-point runs gave 0.98 and 1.02 again. The 2020 to 2026 seasons alone,
  121 weeks the model was not fitted on, gave 0.96 (0.92 to 1.01) and 1.02 (0.97 to 1.06).
- The baseline, at 1.06, fitted best at 1.09, 1.07 and 1.08, with ranges of 1.05 to 1.13,
  1.04 to 1.11 and 1.04 to 1.12. Each holds 1.06.
- The link between two players in the same game came out at 0.00 under all three
  scorings for both sources, with teammates between -0.03 and -0.02 and opponents at
  +0.02. `SAME_GAME_LINK` is 0.
- The calls as a whole were in line under every scoring. The model's calls stated 61.9%
  and were right 62.2% of the time with no points, 62.3% and 62.5% with half a point,
  and 62.7% and 62.6% with a full point. More points for a catch made the calls a little
  surer on average, and they stayed right as often as they said.
- So one value of each setting fits all three scorings, and none moved. The model's fit
  leans wider as the points for a catch rise, from 0.98 to 1.02, but the ranges overlap
  around 0.99, so the weeks replayed cannot tell a setting for each scoring from one for
  all of them. A run over more seasons that puts one scoring outside the range is what
  would justify a separate setting.
- The calls stated above 90% stay too confident under every scoring: the model's were
  right about 4 points less often than stated, each outside its margin. That is the
  fault the earlier runs found under half a point, and it is a matter for the
  projections, not the spread.
- The owner can run `sportstools backtest --league` on their own leagues, for each one's
  scoring and lineup shape. Its output names the league, so it stays out of the
  repository.

#### Teams that have moved, in replays of 2019 and earlier

nflverse's statistics name the Rams, Chargers and Raiders LA, LAC and LV in every season, but
its schedules and injury reports name them as they were then: STL to 2015, SD to 2016 and OAK
to 2019. Only LA used to be mapped to Sleeper's name, so in a replay of those seasons their
players found no game, had no projection and were left out of the grading.
`scripts/backtest_stash.py` mapped them itself. Now `TEAM_NAMES` in
`src/sportstools/projections/nflverse.py` maps each old name to today's, and the script relies
on it. The change was measured on nflverse's public results for 2012 to 2026, from files
already downloaded, with stand-in ids and none of the owner's leagues, replaying each season
with today's code with the old names and the new:

- From 2020 on the schedules use today's names, so the weekly commands and the web app, which
  read this season and the last, are unchanged: the datasets for each two seasons from
  2020-2021 to 2025-2026 came out the same. A replay of 2020 reads 2019's games too: 137 of
  its 5,999 graded projections from the usage model moved, 125 of them Raiders', by 0.16
  points each on average, or 0.004 over all 5,999. Through the spread model almost every
  spread moved too, by 0.02 points on average.
- The replays of 2013 to 2019 now grade all 32 teams, where they graded 29 in 2013-2015, 30 in
  2016 and 31 in 2017-2019: 41,433 player-weeks against 38,752, 7% more. Under half-point
  scoring, for the players projected for 5 points or more, the usage model's typical miss went
  from 6.521 to 6.502, because the players added missed by less (6.21), and the misses stayed
  the size of their spreads. With today's code the model was 0.109 ± 0.022 points closer than
  the baseline on those seasons with the old names and 0.111 ± 0.021 with the new.
- No script that fits `ModelConfig` is kept, so its fit cannot be run again as it was. As a
  guide, eight of its settings were each moved a step either way on the corrected 2013-2019
  replays, and a curve through the three typical misses gave the best value of each. Grading
  those replays with the added players or without them moved that value by under a sixth of
  a step, apart from `score_prior`, which changed the typical miss by less than 0.001 points
  across its steps. That compares two gradings of the corrected replays, not a fit on the old
  data against one on the new. For `snap_weight` and `yards_prior` the best value lay beyond
  the steps tried (about 0.85 against 0.4 to 0.6, and 1.4 against 2 to 4), where the curve
  only guesses it, so a fit would need wider steps. So the corrected data alone looks
  unlikely to move the settings much. The same check found that on these seasons some
  settings score a little better away from their values, with or without the added players,
  by up to 0.005 points of typical miss (`snap_weight` at 0.6 in place of 0.5). The model has
  changed since the fit, with the injury handoff added on 2026-12-17. Asked on 2026-12-24
  whether to fit it again, the owner answered A: fit it again after
  [#75](https://github.com/JustinGOrefice/SportsTools/issues/75) with a script kept in the
  repository, fitting on 2013 to 2019 and testing on 2020 to 2026, and change a setting only
  if it does better on the seasons it was not fitted on. Later that day the owner chose no
  paid plan for #75, so its betting lines are shelved, and Claude took the refit as no longer
  waiting for #75. The script is now kept, and its run waits for the 2026 regular season to
  end ("Fitting the usage model's settings again", below).
- The figures above from replays of 2013 to 2019, and of 2020 with 2019's games as history,
  were run without those players. The backtest's own figures behind the two spread settings
  were run again under both names, each source with its own setting in place, the default
  lineup, 12 teams, 20 made-up leagues a week and seed 1, under half-point scoring and also
  with no points and a full point for each reception. With the old names today's code gives
  many of the figures above to the digits shown, but not all, since the code has changed and
  2026 has a week or two more. So the change between the two names is the measure. As the
  setting that fits best, with the range that fits about as well:
  - The usage model over 2013 to 2026 went from 1.00 (0.97 to 1.03) to 1.01 (0.98 to 1.04)
    under half-point scoring, and stayed 0.98 (0.95 to 1.02) with no points. On 2013 to 2019
    alone it went from 1.02 (0.97 to 1.07) to 1.04 (0.99 to 1.10) under half-point scoring,
    and stayed 1.01 (0.96 to 1.07) with no points. The 2016 to 2026 and 2020 to 2026 fits
    moved by less than 0.01. Each of these ranges still holds 0.99.
  - With a full point for each reception the model over 2013 to 2026 went from 1.02 to 1.03,
    with 0.99 to 1.06 about as good both ways. But that range starts just above 0.99, at
    0.991 with the old names and 0.995 with the new, so with either the backtest says these
    calls would have fitted better with wider spreads. The 2026-12-17 run above found a range
    that held 0.99, so over these seasons what moved it out is what has changed since in the
    code or the data, not these teams, which take it a little further. On 2013 to 2019 alone
    the model went from 1.03 (0.99 to 1.08) to 1.04 (0.99 to 1.10), and there it is these
    teams that move the range off 0.99: it starts at 0.986 with the old names and 0.992 with
    the new. The check above said a run over more seasons that puts one scoring outside the
    range would justify a separate setting; this run has the same seasons. The owner chose
    on 2026-12-24 to add one ("A spread setting for a full point a catch", below).
  - The baseline over 2013 to 2026 went from 1.07 (1.04 to 1.11) to 1.08 (1.04 to 1.12) under
    half-point scoring, stayed 1.09 (1.05 to 1.13) with no points, and went from 1.08 (1.04
    to 1.11) to 1.08 (1.05 to 1.12) with a full point. Over 2016 to 2026 it went from 1.06
    (1.02 to 1.11) to 1.07 (1.03 to 1.11). Every range still holds 1.06.
  - The model's calls over 2013 to 2026 stayed in line: stated 62.3% and right 62.5% with the
    old names, 62.1% and 62.1% with the new, under half-point scoring, 61.9% and 62.2%, then
    61.7% and 61.9%, with no points, and 62.7% and 62.6%, then 62.4% and 62.2%, with a full
    point. The link between two players in one game stayed 0.00 for both sources under every
    scoring, with teammates at -0.03 to -0.02 and opponents at +0.02.
  - The baseline's calls stated above 90% over 2016 to 2026, at 92.4%, were right 88.0% of the
    time with the old names and 87.3% with the new: too confident by 5 points with a margin of
    4, where it was 4 with a margin of 4. In those calls the starter was projected 16.2 points
    ahead and finished 13.6 ahead with the new names, against 13.8 with the old: he scored 2.2
    points below his projection and the other player 0.4 above his. The model's calls stated
    at 80% or more on 2020 to 2026 held their gaps either way, projected 10.0 points ahead and
    finished 9.7 ahead.
  - On 2020 to 2026 the model was 0.093 ± 0.020 points closer than the baseline either way.

  The runs with 60 leagues a week were not repeated. The paragraphs above that give these
  figures are left as they were run.
- Left as they were run, because the code behind them is not kept: the injury reports' counts
  over 2016 to 2026 (611 of 612 and the rest), the injury handoff's share and its check on
  2020 to 2026, and the questionable players' figures. Those that read 2013 to 2019, or 2020
  with 2019 as history, may have left these teams' players out. In the check of the model's
  settings above, the handoff's best share came out at about 0.44 with the added players and
  without them, where 0.4 is in use.
- `scripts/prop_link.py`, `scripts/prop_parlay_check.py` and `scripts/narrow_win_prop.py`
  read nflverse's player stats and schedules themselves. They compared a player's team in the
  one with the game's home team, or its favourite, in the other, so in these teams' home
  games, and in `narrow_win_prop.py` whenever one of them was favoured, their players were
  counted as the other team's. The three now put both in today's names through `TEAM_NAMES`.
  `scripts/prop_pair_link.py` compares players' teams in the statistics alone, so it was not
  affected. Running the three again over 2006 to 2025 needs nflverse's statistics before
  2012, which are not among the files kept, so `PROP_LINKS` in
  `src/sportstools/promos/same_game.py` and the figures from these scripts in Phase 5 are left
  as they were run. On the kept 2012 to 2025 files, the corrected names moved the links with
  covering and winning by 0.021 at most (pass attempts with covering, from -0.314 to -0.335),
  none of them crossed two standard errors from zero either way, and the links with the over
  did not move.
- `scripts/cover_chance.py` compared a starter's team in nflverse's statistics with the
  teams in its schedules, so in the seasons before each moved these teams' starters had no
  later games, and none of theirs was counted. It now puts both in today's names through
  `TEAM_NAMES`. Run again on the kept files for 2012 to 2025, the later games in the fit on
  2013 to 2020 (2012's snap counts have no rows) went from 60,394 to 63,973. The 2021 to 2025 seasons it checks the fit on use
  today's names, so their counts are the same, but the chances fitted on the seasons before
  now expect 5,173 of their later games to be missed, where they expected 5,186, and 5,001
  were; and 30,499 pairs of starters to both miss the same week, where they expected 30,652,
  and 27,873 did. No chance kept moved by more than 0.0005, but three of them, to three
  places, moved by 0.001: five weeks ahead from 0.129 to 0.128, six from 0.140 to 0.141 and
  nine from 0.169 to 0.168. `MISS_CHANCES` in `src/sportstools/waivers/cover.py` and the
  other positions' figures in Phase 3 are the new ones. The kickers' measure (#260) was run
  first without the mapping. Run again with it on the kept files, its later games from 2013
  to 2025 went from 13,419 to 13,740 and those missed from 658 to 673. Fitted on 2013 to
  2020, it expects 159 of the later games in 2021 to 2025 to be missed, where it expected
  156, and 408 were, as before. Fitted on the odd seasons, it expects 334 in the even ones,
  and 278 were, where it was 330 and 265. No kicker's chance moved by more than 0.001, but
  six of them, to three places, moved by 0.001: four weeks ahead from 0.046 to 0.045, seven
  from 0.055 to 0.054, ten from 0.067 to 0.068, eleven from 0.092 to 0.091, twelve from
  0.104 to 0.103 and fourteen from 0.122 to 0.123. `KICKER_MISS_CHANCES` and the kickers'
  figures in Phase 3 are the new ones.
- `scripts/week_one_spread.py` reads nflverse through `load_dataset`, so it now counts these
  teams' players, but its run on 2026-12-24 did not. Its measure of the players, taken again
  from the replays above, of 2013 to 2026, gives that run's figures with the old names. Phase
  2 now gives the run from 2014 (week 1 is measured from the first season whose season before
  has snap counts), which was not taken again with the new names. With the new, over 2013 to
  2026, each week's figure against the later weeks' moved by 0.01 or less for both sources
  under each scoring, and every range that held 1 still does: week 1 is 0.99 to 1.04 and
  week 2 0.99 to 1.00, where they were 0.99 to 1.03 and 0.98 to 1.00, and week 3 is as it
  was. With the usage model under half-point scoring, week 1 has 3,043 players in place of
  2,943, at 1.026 (0.982 to 1.075) in place of 1.024 (0.981 to 1.073). Its start/sit calls
  were not graded again, so Phase 2's table is left as it was run from 2014.

#### Fitting the usage model's settings again

`scripts/refit_usage_model.py` is the script the owner chose on 2026-12-24 to keep in the
repository ([#319](https://github.com/JustinGOrefice/SportsTools/issues/319)). It changes no
setting: it prints what it finds. Each week of each season is projected from the season and
the one before, as the backtest cuts the data, with each player on the team he played for.
Every candidate is graded on the same players, those today's settings project for 5 points or
more, by the typical miss under half a point for each reception.

- **Fit.** Each setting in `ModelConfig`'s order is tried at each of its steps with the others
  held, and keeps the step with the smallest typical miss on 2013 to 2019, the one nearest the
  value held when steps tie. When the best is the first or last step tried, the next one
  beyond is tried too, up to four times, so a best value past the steps is found: a weight or
  share stays from 0 to 1, and the rest no lower than 0. `--passes` goes round again. Fitting
  one at a time in that order, and the steps, are Claude's choices.
- **Test.** On 2020 on, each setting that moved is graded alone against today's settings, and
  then all of them together: the average squared miss with the change less without it, with a
  95% margin counting each week as one unit. Claude reads the owner's rule as making a change
  only when it is lower by more than that margin, as for the full-point spread setting.
- **When.** The run is best once the 2026 regular season is over, after week 18, so that 2026
  is whole. A change to a setting then goes in a pull request of its own, with the spread
  settings fitted again on the changed model, since they rest on its misses.

Two changes go with that run, as the owner chose on 2026-12-27, to put right why the chance to
win a matchup runs a little high ([#336](https://github.com/JustinGOrefice/SportsTools/issues/336);
"Other features", item 2, has the figures). What they need was built on 2026-12-28. Nothing in
use changed: every projection and every spread is what it was. How to try them is Claude's
suggestion:

- **A usage decay of the receivers' own.** `ModelConfig` had one `usage_decay` for every position.
  Now each has its own (`qb_usage_decay`, `rb_usage_decay`, `wr_usage_decay` and
  `te_usage_decay`), all still 0.6, and the script fits each.
- **Spreads that run between the five-point steps.** `SpreadShape` in
  `src/sportstools/projections/base.py` names three beside the steps in use: a line between the
  steps' averages, the same with steps half as wide, and one straight line through every past
  squared miss at a position. A source's `spread_shape` says which it uses. Team defences and
  individual defenders keep the steps under each, as their own settings were measured with them.
- **Then the spread settings**, fitted on the changed model. One fitted on the start/sit calls
  comes out about 5% narrow for a lineup, so look at `scripts/matchup_lean.py` as well as the
  calls. Each change is kept only if it does better on the seasons it was not fitted on.

The run, in order:

1. `scripts/refit_usage_model.py` fits the 19 settings and tests them. Besides each setting alone
   and all of them together, it now tests those that do better alone together, and each of those on
   top of the others, since two settings can put right the same thing. A full pass takes about 10
   minutes, where it took 35, since the seasons are replayed side by side. Use `--passes 3`: one
   pass fits the usage decays before the settings that come after them. It stops early once a pass
   changes nothing, and takes up to about half an hour.
2. `scripts/matchup_lean.py --set name=value`, with a `--set` for each setting that does better,
   shows what they do to the chance to win and to the calls, under each shape, before anything is
   changed. It takes about 2 and a half minutes.
3. The owner chooses the settings and the shape. They go into `ModelConfig` and
   `UsageModel.spread_shape`, in a pull request of their own.
4. The spread settings are fitted again on the changed model, with `sportstools backtest`,
   `scripts/full_point_spread.py` and `scripts/matchup_lean.py`.

A trial run on 2026-12-28 is a guide only, since 2026 had not finished: nflverse's public results
for 2013 to 2026 through 2026's week 15, one pass, half a point a catch and none of the owner's
leagues. It takes the place of a first one of 2026-12-26, made with one usage decay for every
position and before the kickers' harder pull. No setting was changed.

- **The fit.** On 2013 to 2019, 12 of the 19 settings moved: `rb_usage_decay` to 0.5,
  `wr_usage_decay` and `te_usage_decay` to 0.8, `snap_prior` 0.25 to 0.1, `snap_weight` 0.5 to 0.8,
  `count_prior` 4 to 6, `yards_prior` 3 to 1.5, `team_prior` 4 to 8, `score_total` 1 to 0.5,
  `limit` 0.2 to 0.3, `baseline_weight` 0.2 to 0.3 and `handoff` 0.4 to 0.5. The typical miss on
  those seasons went from 6.4956 to 6.4797. Receivers and tight ends want a longer memory than
  running backs, which the one setting hid. Beside the other fitted values, 0.7 fits the
  receivers as well as 0.8 does (6.4794 against 6.4797), too close to tell apart.
- **The test.** On 2020 to 2026, 25,849 players in 122 weeks, today's settings missed by 6.5130.
  Four changes did better alone by more than their margin, and are nearly all of what the twelve
  do together:

  | Change | Squared miss, less today's | On top of the other three |
  | --- | --- | --- |
  | `snap_weight` to 0.8 | -0.131 ± 0.053 | -0.078 ± 0.040 |
  | `wr_usage_decay` to 0.8 | -0.071 ± 0.042 | -0.016 ± 0.032 |
  | `baseline_weight` to 0.3 | -0.054 ± 0.034 | -0.014 ± 0.032 |
  | `yards_prior` to 1.5 | -0.016 ± 0.015 | -0.014 ± 0.013 |
  | Those four | -0.193 ± 0.075 | |
  | All twelve | -0.214 ± 0.081 | |

  `snap_weight` does the most. The receivers' own decay and `baseline_weight` do better alone, but
  add nothing clear on top of the other three. `rb_usage_decay` at 0.5 (+0.043 ± 0.023) and
  `limit` at 0.3 (+0.019 ± 0.014) did worse by more than their margins. Every change is small: all
  twelve cut the typical miss by 0.016 points, about 0.3%. Whether a change is judged alone or on
  top of the others is the owner's call when the real run is in.
- **What the test is worth.** The four were picked from the twelve on these same seasons, so their
  figures are a little flattered, those of `yards_prior` most, which passed by the least. Those of
  all twelve are not. The run after week 18 adds three weeks to these 122, so it will mostly
  repeat this one and is not a fresh check of it.
- **The shapes.** Between projections of one position the squared miss grows in nearly a straight
  line. So the steps are furthest out for the players who do not start: those projected for 2.5
  to 5 points missed 1.17 times as far as their spreads said, and those for under 2.5 points 0.77
  times. The straight line came within 0.02 of 1 for every size. It also told best how far players
  miss, on both halves of the seasons, by the loss `scripts/matchup_lean.py` gives (in
  thousandths, less the steps', below 0 better):

  | Shape | 2013 to 2019: everyone, starters | 2020 to 2026: everyone, starters |
  | --- | --- | --- |
  | A line between the steps | -29.7 ± 6.2, -7.7 ± 3.1 | -21.3 ± 4.9, -4.3 ± 3.3 |
  | The same, steps half as wide | -45.4 ± 7.9, -4.1 ± 3.6 | -41.3 ± 7.4, -3.7 ± 4.0 |
  | One straight line | -51.4 ± 8.9, -8.9 ± 3.6 | -53.8 ± 10.6, -7.9 ± 3.7 |

  Kickers are the exception. For every kicker the line came out at 2.4 ± 3.5 above the steps on
  2013 to 2019 and 5.2 ± 3.2 above on 2020 to 2026, so they could keep the steps.

  How the line weighs its players was picked with every season in view, so its lead is a little
  flattered. In scratch code, weighing them all alike, or the bigger projections less still, came
  out level with it for starters and no better for everyone.
- **The chance to win**, won less given, in points, with 0.99 on every shape:

  | | Today's settings | The four |
  | --- | --- | --- |
  | The steps in use, 2013 to 2026 | -0.8 ± 0.7 | -0.6 ± 0.6 |
  | One straight line, 2013 to 2026 | -0.5 ± 0.7 | -0.3 ± 0.6 |
  | The steps in use, 2020 to 2026 | -1.1 ± 1.0 | -1.1 ± 0.9 |
  | One straight line, 2020 to 2026 | -0.9 ± 1.0 | -0.9 ± 0.9 |

  So the line moves it a little on both halves of the seasons. The four leave it where it was on
  2020 to 2026, the seasons they were not fitted on: a small lean is left there with the steps, and
  with the line its margin just reaches 0.
- **The receivers** are better but not put right. A projected difference of 1 point between two who
  start is worth 0.90 ± 0.07 with the four, where it was 0.85 ± 0.07, and 0.89 with their own decay
  alone. With either, a receiver still finishes 0.05 ± 0.02 points lower for each point his last
  game was above his average, where it was 0.07 ± 0.02. The decay alone leaves the chance to win at
  -0.8 ± 0.7.
- **The start/sit calls** come out right more often than they say, by 0.6 ± 0.4 points with the
  four and the line, where today's are level. A little over half of that comes with the four and the
  rest with the line. It is no sign of wrong spreads: with every projection and spread right, the
  calls still fit best about 5% narrower than lineups do ("Other features", item 2).
- **What to fit the spread setting on.** With the four and the line, spreads at 0.99 fit lineups
  best at 1.00 times their size on 2013 to 2019 and 1.05 on 2020 to 2026, and the calls at 0.97 and
  0.94. All four ranges hold only 0.97 to 0.98, a setting of about 0.96 to 0.97. There the calls
  come out at about +0.4 ± 0.4, but the chance to win is back at -0.6 ± 0.6. So whether the setting
  is fitted on the lineups or the calls is the owner's decision with the rest.

#### A spread setting for a full point a catch

The replays above put the usage model's range with a full point for each reception just past
its setting, 0.99. Asked on 2026-12-24 whether full-point scoring should have a setting of its
own, the owner answered A, to add one. Claude had recommended B, keeping one setting and
looking again if a league of the owner's moved to a full point, since none of the owner's
leagues scores a full point a catch. One of them gives tight ends half a point more, which
brings theirs to a full point, so in the owner's leagues the setting changes only those tight
ends' spreads. Later that day, answering another question, the owner said that a feature is
not dropped because none of the owner's current leagues uses it.

- `MODEL_FULL_POINT_SPREAD_SCALE` in `src/sportstools/projections/spread.py` is 1.03: the
  setting that fitted best in the replays above with the new names and a full point for each
  reception, 1.029, with 0.995 to 1.064 fitting about as well, over the 2013 to 2026 seasons,
  241 weeks, with the default lineup, 12 teams, 20 made-up leagues a week and seed 1. The
  same replays fitted best at 1.01 (0.98 to 1.04) with half a point and 0.98 (0.95 to 1.02)
  with none, both holding 0.99, so `MODEL_SPREAD_SCALE` stays 0.99.
- The baseline keeps one setting for every scoring: with a full point its calls fitted best
  at 1.08, with 1.05 to 1.12 fitting about as well, which holds its 1.06.
- Each player has the setting for what a catch scores him in the league: the points for each
  reception and the league's bonus for each reception by his position (`catch_points` in
  `src/sportstools/sleeper/models.py`, `spread_settings` in `spread.py`). Half a point or less
  gives 0.99, and a full point or more 1.03. The rest are Claude's choices: applying it by
  player, so a tight end whose premium brings his catch to a full point gets 1.03 in a
  half-point league; applying it to every position, quarterbacks and kickers too, since the
  fit took every call of a full-point league together; giving a catch between half a point
  and a full one a setting in proportion between the two; and keeping 1.03 for a catch worth
  more than a full point. No scoring between half a point and a full one, or above a full
  point, was measured.
- The backtest's `Spreads:` line and its best-fitting spread name the setting the replay used:
  with `--ppr 1` and the usage model, 1.03 (`MODEL_FULL_POINT_SPREAD_SCALE`). With
  `--league`, the players whose catches score another setting through a bonus for their
  position are named beside it, with their setting times the multiple fitted on every call.
  Their calls are not fitted apart, so that figure takes the same multiple for them as for
  the rest.
- The replays of 2013 to 2026 with the new names and a full point for each reception were
  graded again with every spread at 1.03 in place of 0.99, which is all the setting changes
  under that scoring. The calls fitted best at 1.00 times the spreads used (0.97 to 1.03), so
  the range holds the setting in use, and they stated 62.0% and were right 62.2% of the time
  (± 0.4), where at 0.99 they stated 62.4% and were right 62.2%.
- 1.03 was fitted on seasons that hold the 2020 to 2026 seasons that would test it, so on
  2026-12-25 it was graded on seasons it was not fitted on
  ([#294](https://github.com/JustinGOrefice/SportsTools/issues/294)), with
  `scripts/full_point_spread.py`. The script replays the seasons with the backtest's code and
  the usage model, with a full point for each reception. It fits the multiple of every spread
  on the 2013 to 2019 calls alone, and grades the 2020 to 2026 calls of the same replay at that
  fit, kept to two places as the settings are (Claude's choice), at 0.99 and at 1.03,
  multiplying each spread by the ratio of the two settings. It ran on nflverse's public results
  for 2013 to 2026, 241 weeks, with 2012 used only as history, every spread replayed at 1.03,
  the default lineup, 12 teams, 20 made-up leagues a week and seed 1, and none of the owner's
  leagues. It prints totals only.
  - Fitted on 2013 to 2019, 119 weeks and 199,920 calls, the setting that fits best is 1.039,
    with 0.988 to 1.093 fitting about as well. That range holds 0.99, where the run above with
    the moved teams' players counted started it at 0.992. The 2020 to 2026 calls alone, 122
    weeks and 204,960 calls, would fit best at 1.015 (0.970 to 1.062).
  - The same day the method and those earlier figures were checked. Replayed with the
    full-point setting at 0.99 in place of 1.03, the 2013 to 2019 calls were the same calls,
    with the same gaps and results and every spread 0.99/1.03 times as wide, and they fitted
    best at the same 1.039 (0.988 to 1.093). So grading the calls at another setting by the
    ratio of the two gives what a replay at that setting gives. `sportstools backtest --source
    model --ppr 1` over 2013 to 2019 gives 1.04 with 0.99 to 1.09, with that day's code and
    with the code as [#280](https://github.com/JustinGOrefice/SportsTools/pull/280) merged it.
    Over 2013 to 2026 the calls as a whole fit best at 1.026 (0.992 to 1.062) with either,
    where the run behind 1.03 gave 1.029 (0.995 to 1.064). So the code merged since did not
    move these figures. Whether the files read from nflverse or the code that run used before
    it was merged did, this check cannot tell. 1.026 still rounds to 1.03, and that range
    still starts just past 0.99.
  - On 2020 to 2026, at 1.04 the log loss was 0.644212 and the Brier score 0.225741, and the
    calls stated 62.0% and were right 62.7% of the time (± 0.6), which is too cautious by more
    than the margin. At 0.99 they were 0.644213 and 0.225722, with 62.5% stated, and at 1.03
    0.644195 and 0.225731, with 62.1% stated, both in line. The calls are right as often at
    every setting, since a setting changes what a call states and not which call is made.
  - The log loss at 1.04 less that at 0.99 is -0.000001 ± 0.000203, with each week as one
    unit, and at 1.03 less that at 0.99 it is -0.000018 ± 0.000164. Both are inside their
    margins, so neither setting is shown to do better than 0.99 on these seasons.
  - Two readings here are Claude's: that the owner's rule of 2026-12-24 for fitting the usage
    model's settings again (fit on 2013 to 2019, test on 2020 to 2026, and change a setting
    only if it does better on the seasons it was not fitted on, under "Teams that have moved"
    above) applies to this setting, and that doing better means a log loss lower by more than
    its margin. Read that way, the rule does not keep the 2013 to 2019 fit, and it would put
    the value back to 0.99, every other player's setting. That is in effect the one setting for
    every scoring that Claude recommended on 2026-12-24 and the owner chose against. Read
    against the setting in place instead, moving it to 0.99 is a change that does no better
    either, by 0.000018 ± 0.000164, and the rule would keep 1.03. Asked on
    2026-12-25 whether to keep 1.03, set it to the 2013 to 2019 fit, 1.04, or set it to 0.99,
    the owner chose to keep 1.03, as Claude had recommended, so
    `MODEL_FULL_POINT_SPREAD_SCALE` stays at 1.03.

#### Injuries in the usage model

On 2026-12-17 the owner asked for the next issues to be picked up, and
[#79](https://github.com/JustinGOrefice/SportsTools/issues/79) was one. Its first three
steps were built that day, and the last three were settled by 2026-12-18, when the issue
closed, as the three sections after this one record.

- The terms were read first. nflverse publishes its injury reports, through `nflreadpy`'s
  `load_injuries`, from the 2009 season. The licence of the nflverse-data repository,
  read the same day, puts all its data under CC BY 4.0 with no exception for any
  dataset, which asks for attribution. Every page and report's credit line now names the
  injury reports with the statistics and schedules. No other injury source is used.
- Each report row has a game status (out, doubtful, questionable or none) and the time it
  was last changed. Over the 2016 to 2026 regular seasons, for players with at least 5
  chances in their team's game before, those listed out missed the game 611 times in 612,
  doubtful 143 in 146 and questionable 382 in 1,553, about one in four. So a past week
  counts the players its report listed out or doubtful. Only 24 of 78,329 rows were
  changed after their team's kickoff, and those are dropped, so a week is read as it stood
  before the game. A row with no time is kept.
- By 2026-12-19, nflverse's reports for the 2025 and 2026 seasons carried no time column
  at all; 2016 to 2024 still do. Asking for the column stopped every league page and
  weekly command with polars' own error, which the loader did not catch. Since then the
  time is read only where nflverse publishes it, so those seasons' rows are all kept, and
  a polars error in any of nflverse's downloads is caught like a failed download: the
  optional data is left out with a warning, and missing results say why. A test downloads
  the 2025 reports, beside the 2024 season it already read.
- The model hands part of an absent player's expected chances (pass attempts, carries
  and targets) to the teammates left at his position, in proportion to the chances each
  already expects, or to the whole team when nobody at his position has any. The share
  is multiplied by the usage decay, 0.6, once for each game in a row he has already
  missed, because his teammates' usage already shows those games.
- The share was fitted on the 2013 to 2019 seasons, the model's own fitting seasons,
  under half-point scoring, on players projected for at least 5 points. Any share from
  0.3 to 0.6 did about as well, and 0.4 was best: the typical miss fell by 0.008 ± 0.005
  points overall, 0.04 ± 0.02 on the players handed chances and 0.09 ± 0.04 on the
  running backs among them. Handing the chances to the whole team, or without the
  allowance for games missed, did worse, and a separate share for carries added nothing.
- On the 2020 to 2026 seasons, 121 weeks the share was not fitted on, the backtest's own
  comparison (`backtest --compare`, 20 leagues a week, seed 1, 42,791 projections) gave,
  under half-point scoring: a typical miss 0.012 ± 0.005 points closer, from 6.544 to
  6.533 on the 25,568 players projected for at least 5 points; running backs 0.022 ±
  0.010 closer, receivers 0.007 ± 0.005, quarterbacks and tight ends inside their
  margins; and lineups 0.08 ± 0.06 points a week better, from 96.30 to 96.38, over 29,040
  lineups, with a different lineup on 10% of rosters. No-point and full-point scoring
  gave the same: closer by 0.01, and lineups better by 0.08 and 0.09. On the 500
  player-weeks whose projection rose by a point or more, the typical miss fell from 7.86
  to 7.40 points and the projections, 2.6 points too low before, were 0.8 too low after.
  The projections as a whole ran a little above what the players scored, by 0.06 points
  before and 0.13 after, so the chances handed on lift the players left a little more
  than their results do on average. The gain is small and real, so the share stays at
  0.4, `handoff` in `ModelConfig`.
- All of this ran on nflverse's public results for 2012 to 2026, with stand-in ids in
  place of DynastyProcess's table and none of the owner's leagues, in scratch code that is
  not kept.
- In the weekly commands nflverse's report is a week behind, so Sleeper's injury status
  decides who is absent: out or doubtful for the next week to be played, and injured
  reserve, suspended and the other statuses that rule a player out for any week, as the
  waiver engine already counted them. The baseline is unchanged: it averages a player's
  own games, so an absent teammate changes nothing in it.
- The next week to be played is looked for from Sleeper's week on, since #440 (2027-01-01). Before
  that a game of an earlier week with no score, in a schedule read before the game ended or for
  a game that was never played, was taken for the next one. Then this week's Out, Doubtful and
  Questionable statuses changed nothing.
- The start/sit reasons say when a player's projection counts a point or more of an
  absent teammate's chances, and name him. When the call would go the other way without
  those chances, they say it rests on the absence. The waiver reasons say the same for
  the week ahead, and the model's notes under start/sit and waivers say what it does.

#### Questionable players

- nflverse's own injury reports give the sit chance, so no other source is needed. They
  were read as above, for the 2013 to 2026 regular seasons: each player's last status
  before his team's kickoff, against whether he then played, and the usage model's
  projection for him that week from only what was known before it, under half-point
  scoring, for players projected for at least 5 points.
- Players listed questionable sat 33.5% of the time in 2013-2019 and 32.2% in 2020-2026,
  about one in three. (The one in four above counts every player with 5 chances the game
  before, projected high or not.) Those who played scored 0.891 of their projection in
  2013-2019 and 0.887 in 2020-2026, against 0.989 and 0.992 for players with no status.
  By position the shares moved from one span to the other with no steady pattern, so
  one share covers all positions. Practice reports split them further. Sleeper's
  documented player object has a `practice_participation` field, empty in its example;
  the tool does not read it yet.
- The cut was tested on start/sit choices: each questionable player against every
  healthy player at his position projected for 0.4 to 1.1 times his points that week,
  starting whichever ranks higher. Fitted on 2013-2019, a cut to 0.85 to 0.9 scored best
  for a manager who starts someone else once the player is ruled inactive, and a cut to
  0.65 for one who never checks. On 2020-2026 (54,127 pairs), cutting to 0.89 gained
  0.06 ± 0.01 points a choice for the manager who checks and 0.55 ± 0.02 for one who
  does not. Taking the sit chance off as well, to 0.61, gained 1.06 ± 0.03 for the one
  who does not check but lost 0.40 ± 0.03 for the one who does. The pairs share players,
  so those margins are too narrow, but the signs held in both spans.
- The tool tells the manager to check that a questionable starter is active and names
  who to start if he is not, so it takes the cut, `QUESTIONABLE_SCORE` of 0.89, and
  leaves the sit chance to the reasons. A player listed questionable for the next week to
  be played is projected at 0.89 of his projection in start/sit, waivers, values and the
  chance to win, and the points his absent teammates hand him are cut the same way. A
  later week, and a week already played, are not cut. The reasons say how much was cut
  and that about one in three sit. A player's value in the seasons after this one goes by
  his projection before the cut.
- On the same 2020-2026 players, the cut took the typical miss of questionable players
  who played from 4.41 to 4.08 points, and their projections, 1.12 points too high
  before, to 0.03 too low. The backtest itself still grades only players who played and
  does not read questionable statuses, so it does not show the cut.
- This ran on nflverse's public results with stand-in ids, in scratch code that is not
  kept.

#### Injured free agents

- No documented source gives a return date. Sleeper's documented player object has an
  `injury_start_date` and no return date, and nflverse's injury reports end at the game
  status. Since 2022 the NFL lets a player on injured reserve come back once he has
  missed four of his team's games, so the first week he may play follows from the week
  he went on it. nflverse's weekly rosters, through `nflreadpy`'s `load_rosters_weekly`,
  give that week: a player on injured reserve has the status code R01, or R48 once his
  team designates him to return. They are under the same CC BY 4.0 licence, and the
  credit line now names the rosters. Only the current season's rosters are read.
- How often such players came back was measured on the 2022 to 2026 rosters and results,
  for players who had scored 4 PPR points a game or more that season before going on
  injured reserve. Of the 141 who went on it in 2022 to 2024 with games left to come back
  for, 58% did not play again that season. Of those still out, 19% played in the first
  game they were allowed to, 16% in the second, about 9% in each of the next four, and
  none after that. On 2025 and 2026 (102 players) the first two were 20% and 11% and 61%
  did not come back. Those chances, fitted on 2022 to 2024, expected the 2025 and 2026
  players to have come back for 183 of the 482 games they were allowed to play, and they
  had for 182. Those who had scored 8 points a game or more came back a little less
  often, about one time in three in both spans, so for them the chances may run a little
  high. The samples are too small to give them chances of their own.
- A free agent listed IR by Sleeper and on injured reserve in the latest weekly roster is
  counted in the waiver targets from the first week he may play, each week at his
  projection times the chance that he has come back by then, from these chances. Games
  he was allowed to play that have passed without him are not counted. That is less than
  he adds once he is back, so he is never suggested on points he may not score. The reason
  gives the week he went on injured reserve, the first week he may play and his chance
  to be back by the last week shown.
- In a dynasty league a free agent ruled out by injury can be a stash: what he is worth
  in the seasons after this one does not wait on his return. Before, every free agent
  ruled out by injury was left out of the stashes.
- This ran on nflverse's public rosters and results, in scratch code that is not kept.

#### A fresher injury report for the alerts

The sources were checked on 2026-12-18 for an injury report fresher than Sleeper's daily
player list. None that is free and documented was found to have a newer one out before the
alerts' check for the 1 PM games, at noon on a Sunday:

- Sleeper asks for its player list, which carries the injury statuses, to be fetched at
  most once a day.
- nflverse's injury reports are rebuilt at 2 AM Eastern, and in season since 2026-12-11 again at
  noon, so the newer one comes as the alerts check. (The check of 2026-12-18 recorded "about once
  a day", corrected on 2026-12-27.) On 2026-12-17 the file was last rebuilt at 17:01 UTC, and it
  already held that week's practice reports.
- SportsDataIO prices its licences on request. Its free trial's data is scrambled on
  purpose, so it cannot be used for real, and its free personal tier has only last
  season's data.

The owner chose on 2026-12-18 to keep the alerts on Sleeper's daily list. Since #209,
`refresh --watch` fetches it at 11:40 AM Eastern each day, before the alerts' check for the
1 PM games, as Phase 4 records.

Left out of the injuries:

- A questionable player hands nothing on to his teammates.
- The sit chance itself, for a manager who does not check before kickoff. The owner
  chose on 2026-12-18 to leave it out.
- The day a player on injured reserve will be back, which no documented source gives.
  Only the first week he may play and the chance that he does are counted.
- An injury report fresher than Sleeper's daily player list, for the alerts. No free
  documented source was found to have one in time, as above.
- Who takes over in practice. The share goes by the chances each teammate already
  expects, so a backup who has not played yet gets none of it.

#### Kickers

Kickers were projected too far apart: the best ones too high and the rest too low
([#349](https://github.com/JustinGOrefice/SportsTools/issues/349), found on 2026-12-27
while looking into #336). Both sources take a kicker from the baseline, which pulled him towards
the average kicker by the weight of one game, as it does the players on offence. Kickers differ
from each other less than their recent games do, so they need a heavier pull. Claude fitted one of
their own on 2013 to 2019 and tried it on 2020 to 2026, through 2026's week 15, with
`scripts/kicker_pull.py`. The owner chose the 12 games it found on 2026-12-27, on the figures below
(`kicker_prior_games` in `projections/baseline.py`). It is on the server since 2026-12-28, and so
is the spread below (Phase 4). Margins are 95% and count each week as one unit.

| 2020 to 2026, 3,567 projections in 122 weeks | A pull of 1 | A pull of 12 |
| --- | --- | --- |
| Typical miss, in points | 4.73 | 4.61 |
| What a projected gap of 1 point was worth | 0.37 ± 0.11 | 0.79 ± 0.19 |
| Calls between two kickers: stated, right | 60.4%, 54.3% | 56.1%, 55.2% |
| The 3 ranked first each week: projected, scored | 10.7, 9.0 ± 0.5 | 9.3, 9.1 ± 0.5 |
| The ones ranked 21 and lower: projected, scored | 6.3, 7.3 ± 0.3 | 6.9, 7.1 ± 0.3 |

- **The test.** The average squared miss was 1.11 ± 0.34 lower on those seasons, which the pull
  was not fitted on. On 2013 to 2019 it was 0.95 ± 0.28 lower.
- **Not exactly 12.** On 2013 to 2019 anything from 8 to 20 missed by about as little, and 14 as
  little as 12. The later seasons alone would pick about 20.
- **Who is counted.** Only kickers who had tried a kick in the games a projection rests on. One
  man nflverse lists as a kicker never tried one: 32 projections in 2014 to 2016, no points in any.
  With him counted the fit picks 8, and leaving out any other one kicker hardly moves it. Leaving
  him out was Claude's suggestion, made after the later seasons had been looked at, so 12 against 8
  is less sure than either against 1. On those seasons 12 did better than 8, by 0.08 ± 0.05.
- **Gaps are still a little too wide**, by the 0.79 above. Halving how far the points expected of
  his team may move a kicker, to 5%, would bring that to 0.96 ± 0.25, but the kickers would not be
  missed by less (a squared miss 0.03 ± 0.08 higher on the later seasons). So it was left out, by
  the owner's rule of 2026-12-24 for a setting.
- **The kickers who start.** In the made-up leagues of `scripts/matchup_lean.py`, 2013 to 2026, a
  projected gap of 1 point between two starting kickers is worth 0.90 ± 0.36, where it was 0.39 ±
  0.17, and the third projected highest fall 0.45 ± 0.29 points short, where they fell 1.74 ± 0.32
  short. The chance to win a matchup stays 0.8 ± 0.7 points too high, for the reasons #336 has.
- **The gaps more than the order.** Over every choice between two kickers of a week the pick changes
  in about 1 of 8, and the kickers picked are about as good: they scored 0.02 ± 0.03 points more on
  2013 to 2026, and 0.06 ± 0.05 more on 2020 to 2026. The gain is in how far apart they are said to
  be.
- **Checked from scratch.** A version written without the project's code gave the same figures for
  pulls of 1 and 8. The change does better in each of the 14 seasons, and under nine ways to
  score a kicker, field goal yards among them.
- **What it moves.** The edge of the best kicker over the 13th, on 2013 to 2025: 25 points over
  the last 9 weeks of a season at a pull of 1, and 10 at 12. In a dynasty league between seasons
  the best kicker's value in the later ones went from about 97 points to 9, at 27 years old, and is
  19 with the spread below. So the waiver targets, the bids, the values and the trades count kickers
  for less.
- **Later values count a small spread since 2026-12-28**
  ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)). With the harder pull the best 6
  kickers were said to add 6 points in the five seasons after, and those ranked 7 to 12 nothing. The
  other positions' values count how far past players' scores ended from the rate carried to them
  ("Player values"), and kickers had been left out of that at the old pull, when they were said to
  add too much. The owner chose on 2026-12-28 to count how far a kicker's own projection moves
  instead: 0.088 to 0.100 of the replacement kicker's points a game, one to five seasons on, and the
  fifth for the later ones. `scripts/kicker_spread.py` fits it and checks it.
- **Why not from their scores.** Chance made up 84% (73% to 102%) of the variance between kickers'
  seasons, against 15% to 33% at the other positions on offence. A spread from the scores counts the
  good seasons nobody could have picked. So what kickers went on to add was counted two ways: with
  hindsight, as `scripts/backtest_stash.py` does, and week by week, for a manager who starts a
  kicker only when his projection is among the best. Fitted on the seasons to 2012 and tried on
  kickers valued in 2013 to 2020 at weeks 0, 4, 8 and 13, in points over five seasons:

  | | 12 teams: ranks 1 to 6, 7 to 12, 13 to 24 | 8 teams: ranks 1 to 4, 5 to 8, 9 to 16 |
  | --- | --- | --- |
  | Added, with hindsight | 36.8, 22.0, 22.1 | 33.6, 23.0, 17.4 |
  | Added, week by week | 30.6, 11.8, 12.5 | 17.0, 9.8, 2.6 |
  | Said, with no spread | 6.3, 0.2, 0.0 | 4.5, 0.1, 0.0 |
  | Said, with this spread | 15.9, 7.0, 3.4 | 14.3, 6.8, 3.9 |
  | Said, with one from their scores | 31.9, 21.4, 15.2 | 30.6, 21.2, 16.4 |
  | Squared miss, this spread less none: hindsight, week by week | -266 ± 81, -169 ± 63 | -250 ± 83, -65 ± 55 |
  | The same, one from their scores less none | -593 ± 263, -254 ± 179 | -510 ± 259, +96 ± 167 |

  The margins are 95% by season valued. So this spread passes the owner's test for a setting on both
  counts in both sizes, and one from the scores does not, week by week, with 8 teams. The spread in
  use is fitted on kickers valued in 2005 to 2024 and is a little smaller than the one tried: with
  it the best 6 with 12 teams are said to add 14 points, not 16.
- **What it changes.** In made-up leagues of 12 teams, valued before and during the 2013 to 2020
  seasons, the waiver moves changed for 27 of 80 teams. They told 11 to end with two or more
  kickers, where they told 2. With the other positions' kind of spread (0.22 to 0.26) they told all
  80, because a pickup who only covers for a starter is listed without the 60-point margin. Between
  seasons a team's only kicker was the player worth least to it in 63% of the 12-team rosters, where
  he was in 88%, and in 79% of the 8-team ones, where he was in 96%. Those leagues used the spreads
  fitted to 2012.
- **How sure it is.** The gain is in the level of kickers' values, and it does not help to choose
  between two of them. It rests on 73 kickers with 12 teams and 62 with 8. With each kicker as one
  unit, and not each season, the week-by-week gain is 169 ± 157 with 12 teams and 65 ± 98 with 8.
  One kicker supplies 45% of it with 12 teams and 68% with 8. Without him it is 98 ± 62 and 22 ± 57
  by season. The five seasons after one year overlap the next year's, so the margins by season are
  too narrow.
- **What was fitted on the seasons tried.** The curve's survival and yearly fall were. With those
  fitted to 2012 too, the week-by-week gain with 8 teams is 58 ± 64, just short of its margin. So
  was the pull of 12 games, on 2013 to 2019. At a pull of 20, which missed by about as little, the
  week-by-week gain is 139 ± 26 with 12 teams, and with 8 it is 33 ± 42, short of its margin.
- **Tried and left out.** Taking out the age curve's fall of about 4% a season looked as good as
  this spread over five seasons with 12 teams, and with 8 it was worse week by week, by 109 ± 106.
  Over careers counted to 2025, for kickers valued at week 8 of 2005 to 2020 with the curve fitted
  to 2012, it had the best 6 adding 69 points, and one kicker 290. They added 61 with hindsight and
  31 week by week. Of 11 other models with up to three fitted figures, the three picked on earlier
  seasons did not beat a spread from the scores by their margin on kickers valued from 2016 on, by
  either count. Looked at afterwards, one spread of about 0.14 for every season ahead, fitted to the
  week-by-week count, beat it by that count (174 ± 123 over five seasons, with 12 teams) and not
  with hindsight.
- **Unchanged.** Kickers missed 1.03 ± 0.03 times the spread stated, so the spread settings stay,
  and the links of a team defence with the kickers in its game would move by about 0.01. No other
  position's projection moves.
- **A man who only kicks off** is projected higher the harder the pull, near the average, though
  he scores nothing. There were 10 such games in 2020 to 2026. In 7 he ranked last or next to last of
  the week's kickers, and in two, soon after he had been kicking, 15th.

The checks of single seasons, scorings and links were run in scratch code that is not kept, at a
pull of 8, and those of the order in scratch code at 12. Of the later values, the script gives the
table, and scratch code gave the share that is chance, the made-up leagues, the checks of how sure
it is and what was left out.

#### Team defences

Team defences were projected from 2026-12-26 (part of
[#1](https://github.com/JustinGOrefice/SportsTools/issues/1), whose values needed them), by a
model of their own in `projections/defence.py` that both sources hand them to. None of the
owner's leagues for 2026 starts one; the leagues of 2021 to 2024 did.

- **Data.** A defence's past games are built from nflverse's team statistics, read with
  `load_team_stats` under the same CC BY 4.0 licence as its player statistics, and the
  final scores in its schedules (`nflverse.defence_logs`). Sacks and punts forced are the
  other team's sacks taken and punts. Points allowed leave out what the other team's
  defence scored, on returns, safeties and two-point returns, but not its kick and punt
  returns. A fumble counts as the defence's when the offence lost it on a play from
  scrimmage and as its special teams' otherwise. nflverse counts a fumble recovered for a
  touchdown the same whichever team recovered it, so no more of those count as the
  defence's than it recovered of the other team's fumbles. A tackle made with a teammate's
  help is solo for the one who made it and assisted for the teammate, as the NFL counts
  them; nflverse keeps the first apart from its solo tackles.
- **Checked against Sleeper.** Over the owner's leagues of 2021 to 2024, read through the
  documented matchups, the stat lines gave the points Sleeper scored a defence exactly in
  1,319 of 1,368 games (96.4%), and 94% to 98% in each league. Of the rest, 25 were a point
  out one way and 14 the other, 3 were 6 out, where the defence recovered fumbles of both
  teams, and a few were 2 or 3 out. Yards allowed, the offence's passing and rushing yards
  less what it lost to sacks, were not checked against a figure of Sleeper's own.
- **Model.** Points allowed follow the betting line: the chance of each of Sleeper's ranges
  is the share of past games, this season and last, in which an offence expected to score
  about as many points left the defence in it, weighted by a normal kernel 2 points wide.
  On 2013 to 2019 the defence's own record made that worse. Yards allowed follow the line
  the same way, 3 points wide, moved by how many more yards than the league the defence
  allowed and the offence gained, each pulled towards none by 32 games. Without a line
  the points expected are the league's, moved by what the defence allowed and the offence
  scored, pulled towards the league's by 8 and 4 games. Every other statistic is the
  league's average times the defence's rate and the offence's rate of giving it up, each
  pulled towards 1 by its group's games (8 and 4 for the frequent ones such as tackles, 64
  and 16 for the pass rush, 128 and 64 for takeaways, 64 and 64 for special teams), with
  all but the frequent ones times the points expected of the offence against the league's
  average, to the power -0.5. Each game counts 0.95 of the one after it, and last season's
  half.
- **Fitted on 2013 to 2019** (119 weeks, 3,584 defences, Sleeper's default scoring for a
  defence at half a point a catch): a typical miss of 6.39 points, against 6.61 for the
  league's average and 6.70 for the defence's own recent average, as the baseline weighs a
  player's games. The log loss of the points ranges was 1.634 against 1.695 for their
  past share, and of the yards ranges 1.752 against 1.806.
- **Checked once on 2020 to 2026** (122 weeks, 3,678 defences): a typical miss of 5.79,
  against 6.04 and 6.12, and an average miss of 4.55 against 4.74 and 4.80. The points
  ranges scored 1.623 against 1.695 and the yards ranges 1.713 against 1.776. 71.3% of
  results were within one spread and 95.7% within two, and the spreads fitted best at
  0.987 times their size (0.959 to 1.017 over a bootstrap of the weeks; 0.980 from week 4),
  with a bias of -0.21. On 2013 to 2019 the fit was 0.997 (0.966 to 1.029). Both ranges
  hold 1, so `DEFENCE_SPREAD_SCALE` is 1 for both sources. `scripts/defence_check.py`
  reruns the check.
- **Links in a game.** A defence's miss runs against the offence it faces. Over 2013 to
  2019, with each team's likely starters, its link was -0.38 with the quarterback it faced,
  -0.31 with that team's kicker, -0.21 with the other defence, -0.16 with its backs and
  -0.10 with its receivers and tight end, and +0.19 with its own kicker; with its own
  quarterback, backs, receivers and tight end it was between -0.08 and +0.05, each within
  about 0.03 over a bootstrap of the weeks. On 2020 to 2026 every one came out within 0.03
  of that. `DEFENCE_LINKS` holds them, and the chance to win, the playoff odds and a call
  between two defences of one game use them. Two players are still linked by
  `SAME_GAME_LINK`, 0, as Other features, item 2, records.
- **Unchanged.** No quarterback, back, receiver, tight end or kicker projection, spread or
  average moved, checked on weeks 1 and 9 of 2025 and weeks 3 and 16 of 2026 with both
  sources. A week takes 0.1 to 0.5 seconds longer to project.
- **Elsewhere.** A defence in a lineup counts in the start/sit calls, the chance to win,
  the waiver targets, the values and the trade analyzer, and the reviews grade one on its
  team's games once nflverse's team statistics are read; without them none is projected
  or graded. A defence whose game is on counts at its points so far and its projection, by
  the time gone and the time left, since what its points allowed so far score only falls.
  The backtest grades defences only for a lineup that starts one. A defence has no age, so
  in a dynasty league its value counts this season only.

Left out of team defences:

- Three-and-outs and fourth-down stops, which nflverse's team statistics do not count, and
  return touchdowns of 50 yards or more and special-teams tackles, which they do not split
  out. Kick and punt return touchdowns count together as `def_st_td`. A team's tackles are
  the sum of its players' (in 1,054 of 1,056 team games of 2019 and 2024), and those count
  the tackles on kicks and punts with the rest: recounted from nflverse's play-by-play on
  2026-12-26, all plays matched every defender's game of those two seasons, and the plays
  from scrimmage alone 86%. Sleeper's scoring has a stat of its own for them,
  `def_st_tkl_solo`, which is not projected. Whether its tackles leave them out is not
  known. They stay in the tackles, as the owner chose on 2026-12-26 (Individual defenders).
- The links between teams in a league that cuts the lowest score, and in best-ball
  leagues' draws, as for two players.

#### Individual defenders

Individual defenders, linemen (DL), linebackers (LB) and defensive backs (DB), were projected
from 2026-12-26 (part of [#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), by a
model of their own in `projections/defenders.py` that both sources hand them to. None of the
owner's leagues starts one.

- **Data.** A defender's games come from nflverse's player statistics, under the same CC BY
  4.0 licence, with his position the row's position group, and from its snap counts: a
  regular-season game with a snap on defence and no row of statistics is a game of none
  (`nflverse.defensive_games`). The snap counts do not give him a game of none before
  nflverse's statistics have a row of his team's game. Sleeper's more exact
  positions (DE, DT and NT; ILB, MLB and OLB; CB, S, SS and FS) are read as the three when a
  player is read, and one listed under two keeps the one his own position falls under. The
  stat names are Sleeper's `idp_` ones, from its public scoring presets. A tackle made with a
  teammate's help is solo for the one who made it and assisted for the teammate, as the NFL
  counts them (checked on 2019's leaders): nflverse keeps the first apart from its solo
  tackles.
- **Tackles on kicks and punts** count with the rest. nflverse's figures include them:
  recounted from its play-by-play on 2026-12-26, all plays matched every defender's game of
  2019 and 2024, and the plays from scrimmage alone 86%. They were 4.8% of defenders'
  tackles (1,511 of 31,157 in 2019, 1,637 of 34,968 in 2024) and about 3% of their points
  under the common scoring, and 750 and 814 defender games scored from them alone. Sleeper's
  scoring has a stat of its own for them, `st_tkl_solo`. Whether its tackles leave them out
  is not known: its documentation does not say, and none of the owner's leagues of 2018 to
  2026 scored a tackle. They stay in, as the owner chose on 2026-12-26. Over weeks 5 to 17
  of 2025 and 5 to 16 of 2026 (13,782 defender games), taking them out lowered a defender's
  projection by 0.15 points on average and 1.42 at most, and the typical miss was 3.265 with
  the choice that matches how the points count them, and 3.270 (left in) or 3.277 (taken
  out) with the one that does not.
- **A week whose snap counts are not out** counts only the defenders with statistics, as the
  owner chose on 2026-12-26; until then it counted none. nflverse's workflow logs show the
  snap counts of all 195 games of weeks 3 to 16 of 2026 out after their statistics, by a
  median of 11 hours and at most 14, and a download is kept for a day. A defender who played
  and did nothing that scores lacks that game until the snap counts are read. Over the same
  25 weeks, with the week before's snap counts taken away from every team, the typical miss
  was 3.269 against 3.298 for leaving the week out, better in 24 of the 25 (0.027 better on
  the same defenders, 0.022 to 0.031 over a bootstrap of the weeks), and 3.265 with the snap
  counts complete. A season without any snap counts, such as those before 2013, counts its
  defenders with statistics the same way.
- **Not checked against Sleeper.** None of the owner's leagues starts defenders, so no
  league's points could be set against the stat lines, as they were for team defences.
- **Model.** The weighted average of his games this season and last, each counting a share
  of the one after it and last season's half as much, plus a game or two of his position's
  average: 0.95 and 2 games for linemen, 0.9 and 1 for linebackers, 0.9 and 2 for
  defensive backs (`DEFENDER_CONFIGS`). Fitted on 2013 to 2019 under a common scoring
  (`DEFENDER_WEIGHTS`, since Sleeper's documentation gives no defaults for defenders), every
  setting near these did within 0.01 of a point of the typical miss. A lean towards an
  opponent whose defenders at the position did more or less gained less than that (3.391
  against 3.398 for linemen, nothing for the others), and so did a rate for each snap times
  his latest share of them.
- **Fitted on 2013 to 2019** (119 weeks, 70,474 defender games, the backtest's standard
  scoring): a typical miss of 3.44 points, against 3.91 for the position's average and 3.50
  for the defender's own recent average, as the baseline weighs a player's games, from his
  games with statistics alone. By position: linemen 3.46, 3.86 and 3.53, linebackers 3.77,
  4.48 and 3.84, defensive backs 3.14, 3.47 and 3.18.
- **Checked once on 2020 to 2026** (122 weeks, 74,846 games): a typical miss of 3.29,
  against 3.75 and 3.34 (linemen 3.18, 3.51 and 3.24, linebackers 3.70, 4.37 and 3.74,
  defensive backs 3.03, 3.40 and 3.07), and an average miss of 2.41 against 2.88 and 2.52.
  76.8% of results were within one spread and 95.3% within two, since most misses are small
  and a few large. The spreads fitted best at 0.994 times their size (0.985 to 1.004 over a
  bootstrap of the weeks; 0.986 from week 4), with a bias of -0.04, and each position's
  range held 1. On 2013 to 2019 the fit was 0.993 (0.982 to 1.003), linemen's alone 0.976
  (0.958 to 0.995). So `DEFENDER_SPREAD_SCALE` is 1 for both sources.
  `scripts/defender_check.py` reruns the check.
- **Links in a game.** Over 2013 to 2019, with each team's two likeliest starters at each
  position and the backtest's standard scoring, a defender's miss ran with his own
  defence's, at +0.21 for a lineman, +0.17 for a linebacker and +0.16 for a defensive back,
  and against the defence his team faced, at -0.05, -0.03 and -0.06. Every other link, with
  the players on offence and with other defenders, was within 0.045 of none. On 2020 to
  2026 every one came out within 0.04 of that (+0.19, +0.16 and +0.13; -0.02, -0.01 and
  -0.05). `DEFENCE_LINKS` holds the six, and every other pair stays at `SAME_GAME_LINK`, 0.
- **Missing a game.** As cover, a defender misses a game at the same chances as a player on
  offence (`MISS_CHANCES`), with a snap on defence standing for a game played. Fitted on 2013
  to 2020 (6,209 of 55,739 later games missed), those chances expected 4,445 of the later
  games of 2021 to 2025 and a factor of defenders' own (0.847) 3,767, and 4,210 were missed
  (`scripts/cover_chance.py`). Linemen missed fewer than the offence's chances said and more
  than a factor of their own did (983, against 1,294 and 679), and linebackers and defensive
  backs about as many as the offence's chances said (1,669 against 1,579, and 1,558 against
  1,573).
- **Age curves.** `sportstools age-curves` on 1999 to 2025 gave each defender position rows
  of its own, and every other row as kept. A defender's value in a dynasty league follows
  them.
- **Unchanged.** No quarterback, back, receiver, tight end, kicker or team-defence
  projection, spread or average moved, checked on weeks 1 and 9 of 2025 and weeks 3 and 16
  of 2026 with both sources. A week projects 311 to 338 linemen, 307 to 351 linebackers and
  406 to 434 defensive backs more, its spreads rest on 2.6 times as many past projections,
  and it takes 0.2 to 0.5 seconds longer with them. The cached dataset grew from 1.8 to
  3.7 MB. A process that loads it and projects one week with its spreads under two scorings
  peaked at 141 MiB, against 125 before: a defender's projections are made again each time
  rather than kept for each past week, which peaked at 182 MiB.
- **Elsewhere.** A defender in a lineup counts in the start/sit calls, the chance to win,
  the waiver targets, the values and the trade analyzer, and the reviews grade him on his
  own games, those of none included. Sleeper's `IDP_FLEX` slot takes any of the three. The
  backtest grades defenders only for a lineup that starts them, and its default lineup
  starts none, so its figures did not move.

Left out of individual defenders:

- Bonuses whose stat names Sleeper's documentation does not give: for 10 or more tackles,
  2 or more sacks, or a return touchdown of 50 yards or more.
- A second position for a player Sleeper lists under two, as for players on offence.
- Taking tackles on kicks and punts out of the tackles, which the owner chose to leave in,
  as above.

### Performance review

The owner asked on 2026-12-10 for a look back at their own decisions, which
[#33](https://github.com/JustinGOrefice/SportsTools/issues/33) tracks in four kinds:
start/sit, drafting, trades and waiver moves. The weekly commands advise on what comes
next, and this grades what was done. It is outside the numbered phases.

- Sleeper's documented API was checked first, on 2026-12-11. Its matchups call answers
  for past weeks with each team's starters, its whole roster and the points every player
  scored under the league's rules. It does not say who was on the reserve or taxi list.
- Grading with hindsight and grading the decision are kept apart. The best lineup there
  was says what was on the bench. The lineup the tool would have picked beforehand says
  what could have been known.

Built on 2026-12-11 in `src/sportstools/review/`, with `sportstools review` to show it,
for the first kind:

- Every finished week of a season is reviewed in each league: the lineup the owner set,
  the best lineup from the same players, and the lineup `start-sit` would have picked
  from the same lineup and bench. The tool's lineup comes from the lineup engine itself,
  with each week projected from only the results before it by the backtest's replay,
  under the league's own scoring and with the projection source in use.
- Where the owner and the tool started different players who both played, the points
  they scored settle the call. A season's calls are counted with how often each side was
  ahead, the probability the tool stated for its picks and how many it rated coin flips.
- A starter whose team played and who has no statistics for the week is sat, as the
  engine sits a player listed as out, and what his replacement scored is counted apart
  from the calls. The replay only knows afterwards that he did not play.
- A starter on a bye is sat as well, and counted on a line of his own, because the
  schedule says so before the week and the tool never starts a player on a bye. His team
  that week is the one he last played for. Anyone the statistics do not follow, such as a
  team defence when nflverse's team statistics could not be read, is placed by the team
  Sleeper lists, as the weekly commands place him.
- The record is given as played, and with the tool's lineups and the best lineups
  against the same opponents' scores.
- A week of the league's playoffs without a game is left out, and so is a best-ball
  league. A regular-season week counts with or without an opponent. In a league that
  drops a team each week, Sleeper empties the roster of a team that is out and shows
  players for it again once the league is over, so nothing after a team's first empty
  week is reviewed. From 2026-12-25 the reviews also read from those matchups the week such
  a league ended, once Sleeper lists it as complete, and grade no week after it for any
  team ([#291](https://github.com/JustinGOrefice/SportsTools/issues/291)). From the same day
  a league Sleeper marks with type 3 has as its last week the one its settings give its last
  two teams, at one cut a week
  ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290)).

Left out of the review of the lineups:

- The reserve and taxi lists of past weeks, which Sleeper does not give. Every player who
  was not starting counts as bench, so the best lineup can hold a player who could not
  have been started without a roster move.
- Injury reports as they stood before each game. A player who was on the field and
  recorded no statistics also counts as not having played.
- A margin on the calls. One season is a few dozen at most, and the output says that it
  is too few to judge the stated percentages by.

It was run against the owner's leagues of 2025 and 2026, on 2026-12-11. The sums were
checked there: each week's differences add up to the gap between the lineups, and no
lineup scored more than the best one. The 2025 run is what showed the weeks after an
elimination. No result of those runs is recorded here, because it is real league data.

Built on 2026-12-11 in the same package, with `sportstools review draft` to show it, for
the second kind:

- Sleeper's documentation was read first. It documents the calls for a league's drafts
  and for a draft's picks, and each pick comes with the round, the pick's number, the
  roster, the user who made it and the player's position at the time. Both calls were
  added to the client.
- A pick is graded on what the player has scored in the season's finished weeks under
  the league's own rules. The points are worked out from nflverse's statistics, because
  Sleeper's matchups only hold the players a team had. A draft that ended after the
  season had begun is graded on the weeks that kicked off after its last pick only.
- Each pick is set against its going rate: the average of the players of the same
  position picked nearest to it, up to three before and three after. That says what the
  league got for the position at that point in the draft. The owner's picks are added up
  against their going rates, and the owner is placed among the teams that drafted.
- Each pick is also set against what was still on the board: the players of the same
  position picked later, or not drafted, who went on to score more. That is hindsight.
  A league can hold more than one draft, such as one for veterans and one for rookies,
  and a player one of them took does not count as left on the board of another.
- Traded picks are followed on the draft board. Sleeper leaves a traded pick in the
  column of the team it began with and gives the roster that made it, and its call for
  one draft says which roster each column began with. That was checked against the
  owner's leagues, where it marks exactly the picks Sleeper's own list of traded picks
  names. A pick counts for the team that made it. The picks the owner's team traded for
  are marked among its own, and the picks it traded away are listed with what the other
  team took with them, graded like any pick.
- Every finished snake or linear draft of a league is reviewed. A keeper is shown and
  not graded. In a dynasty league whose rosters carried over, only the players picked
  later and that year's undrafted rookies count as still on the board, because Sleeper
  does not say who was on the rosters then.

Left out of the review of the draft:

- The decision as it stood on draft day. Both measures are results, so an injury counts
  against a pick as much as a bad choice does. The tool gave no advice on the draft, so it
  has no pick of its own to compare. `sportstools draft`, built on 2026-12-26, ranks the
  players still there during a draft, and the review does not use it.
- Auction drafts, which are named and not graded.
- What a pick is worth beyond this season, in a keeper league. Points and going rates count
  this season only in a dynasty league too; draft day against today, below, counts the
  seasons after it there
  ([#250](https://github.com/JustinGOrefice/SportsTools/issues/250)).
- What a pick was traded for. The review of trades, below, sets the players and picks
  that changed hands against each other.
- Who was managing a team. A pick counts for the team it was made for, whoever entered
  it, so the picks of a manager the owner took over from count as the owner's.

It was run against the owner's leagues on 2026-12-11: two snake drafts and a dynasty
league's rookie draft. No result of that run is recorded here either.

Built on 2026-12-11 in the same package, with `sportstools review trades` to show it,
for the third kind:

- Sleeper's documentation was read first. Its transactions call answers for one week of
  a league with every trade, waiver claim and free-agent move: the type and status of
  each, the rosters in it, the players added and dropped with the roster each went to or
  left, the picks that changed hands with the roster each began with and the one that
  gave it up, and any waiver budget sent. The call was added to the client, and the
  review reads it for every week from the first to the last finished one, keeping only
  the completed trades the owner's roster was in.
- Each trade is graded two ways, and both are results. What each side got in its lineup
  is a player's points in the lineup of the team that got him, in the weeks after the
  trade, from Sleeper's matchups: points on the bench, or after he was traded on or
  dropped, gave that team nothing. What the players scored since, wherever they played,
  comes from nflverse's statistics under the league's rules, and is hindsight: what a
  team would have had if a player had stayed. A player released to make room counts
  among what that team gave up there.
- A week counts when its first game kicked off after the trade went through, which is
  the rule the draft review uses for a draft held in season, and the two now share it.
  A week of the playoffs without a game, and the weeks after a team was eliminated, count
  for nobody, by the same reading of Sleeper's matchups as the review of the lineups.
- A pick of this season's draft is followed to the player taken with it, through the
  draft board's columns as the draft review reads them, and he counts from the later of
  the trade and the draft. Any other pick has scored nothing, so it counts on neither
  measure; the worth today, below, values a dynasty league's picks still to be used since
  2026-12-24 ([#250](https://github.com/JustinGOrefice/SportsTools/issues/250)). Waiver
  budget that changed hands is listed too.
- A league's trades are added up by the lineup measure, with how many the owner came out
  ahead in, behind in and level in.

Left out of the review of the trades:

- The decision as it stood on the day. Both measures are results. The trade analyzer in
  "Other features worth building", built since, judges a trade before it is made but keeps
  no record of its call, so there is still nothing of the tool's own to compare.
- A value for a player beyond this season in a keeper league, which the values leave out
  too. A dynasty league's later seasons and picks still to be used count in the worth today
  since 2026-12-24.

It was run against the owner's leagues later the same day, with the review of the waiver
moves. What that showed is below.

Built on 2026-12-11 in the same package, with `sportstools review waivers` to show it,
for the fourth kind:

- The same transactions call supplies the waiver claims and free-agent moves, complete and
  failed, with the players added and dropped, the bid in a league with a waiver budget,
  and Sleeper's note on a claim that did not go through. The reviews of the trades and
  the moves read the league's transactions through one shared function.
- A pickup is graded three ways, all results. His points in the owner's lineup in the
  weeks after the move, from Sleeper's matchups, by the same crediting as the trades. What
  he scored since wherever he played, from nflverse under the league's rules, beside what
  the player dropped for him scored. And who else was there: the free agents of his
  position that week who went on to score more, with the best of them named. Who was free
  is everyone not on a roster in that week's matchups, which show the rosters once the
  week's moves were made, so the players the move dropped count as free and the ones it
  added do not.
- A claim that failed is listed with its bid, the completed claim settled with it that
  took the player and its bid, Sleeper's note, and what the player scored since: what
  was missed. Its would-be drop is listed too.
- A league's moves are added up: the moves that went through, the players picked up and
  dropped, the budget spent, the failed claims, the lineup points from the pickups, what
  the pickups and the drops scored since, and how many pickups no free agent of the same
  position went on to outscore.
- Reading the matchups for the trades showed that a week Sleeper has no side for a team
  in was being read as the team's elimination. Only a side with no players marks that
  now, as the review of the lineups has always read it.

Left out of the review of the waiver moves:

- The tool's own call for a past week. The `waivers` command needs the projections over
  the weeks ahead, the roster as it stood and the injury reports of the time, and the
  backtest's replay does not keep those. So there is nothing of the tool's own to compare
  yet; the backtest's walk-forward projections could supply it later, as the issue notes.
- The reserve and taxi lists of past weeks, as for the lineups: a player on a roster that
  week counts as taken, wherever he sat.

The owner ran the reviews of the trades and the moves against their leagues of 2025 and 2026
on 2026-12-11. The trades' sums held. The moves showed three things, fixed the same day:
a claim that failed because the owner's other claim for the same player went through was
told that its "winning bid" was the owner's own, and a claim that failed for roster size
was told it was outbid by a lower bid, so a failed claim now says whose claim took the
player and for how much; and in a league that cuts a team each week, the weeks after the
owner's team was out still counted on the "since" measures and were named as graded, so
once Sleeper shows a team without players nothing later counts on any measure, for the
trades too, and the review says from which week. A second run showed a pickup with no week
on the roster in a week the team still had players: he had gone straight onto IR, and
Sleeper's list of a week's roster leaves out the reserve and taxi lists, as the review of
the lineups had found. The reports and the [Fantasy Football guide](wiki/Fantasy-Football.md)
now say that a week on IR counts as a week off the roster. The same gap would have made
another team's IR and taxi players free
agents of the week, so a player a later week lists on a roster, with no claim or free-agent
move putting him there, now counts as rostered in the weeks between. No result of those
runs is recorded here.

With this, each of the four kinds in
[#33](https://github.com/JustinGOrefice/SportsTools/issues/33) is built, and the last
item there, draft day against today, was built on 2026-12-24 with #1's player values and
rookie picks, as below.

The web app gained a Review page on 2026-12-12, with Lineups, Draft, Trades and Waivers
tabs, and `sportstools review --html FILE` writes the same as one page; Phase 4 records
both ([#74](https://github.com/JustinGOrefice/SportsTools/issues/74)).

On 2026-12-23 `review waivers` and the Waivers tab began to show what every waiver claim in a
league with a waiver budget went for, so the owner can learn how the league bids
([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). It is in `review/claims.py`,
worded by `review/claim_report.py`, and reads no new transactions:

- The transactions the review already reads hold every team's claims. Sleeper's documentation
  does not say whose failed claims it lists, and on the owner's leagues it lists the other
  teams' too, with their bids. A player with no other bid is said to have none that Sleeper
  lists. A league where the owner made no move but other teams' claims went through, which
  the review skipped before, is now shown too, and its users are read to name the teams.
- A league gets the number of claims that went through, the median winning bid, the middle
  half's range, the highest and how many went for $0, how many had another team bidding for
  the same player with the median gap to that bid, the median for each position with at least
  5 claims, and a table of the 15 dearest. The owner's own claims that went through each say
  the next bid and what would have been enough, as hindsight.
- The next bid is the highest from another team that was no higher than the winning one. A
  higher bid can fail, when the team had no room for the player or not enough budget, both
  among the reasons Sleeper's help page
  ([Why was my waiver claim invalid?](https://support.sleeper.com/en/articles/3978623-why-was-my-waiver-claim-invalid))
  gives for an invalid claim, so it is named apart with Sleeper's note and nothing is read
  out of the note. The winner's own other claims for the player do not count. On equal bids
  Sleeper's own order decides, which the transactions do not give, so nothing is said about
  what would have won him.
- A failed claim is set against the claim that took the player in the same run of claims, and
  the heading of a claim of the owner's that failed goes by that too. Sleeper gives the claims
  of a run the same time, so times within 5 minutes are taken as one run. The week is no
  guide, since Sleeper lists some losing bids under the week before or after the winning one.
  A claim that failed on a day nobody got the player is no bid against the one that took him
  a day later.

Left out: the claims of a week not finished yet, which the review does not read, so a losing
bid listed under that week is missing until it is over; how the prices moved over the season or
differ by team; and any use of them in the bid `waivers` suggests, which still comes from the
points a pickup adds and the budgets left.

Since 2026-12-25 no review grades a week after a league's last, the last week of its playoffs or
week 17 where its settings do not say, so week 18 is graded in no league whose playoffs end
before it, and a claim listed after the last week is not among the league's. Until then the
reviews graded every finished NFL week. From the same day a claim settled once the last game
of a league's last week had kicked off is not among the league's claims or the owner's moves
either, whatever week Sleeper lists it under
([#296](https://github.com/JustinGOrefice/SportsTools/issues/296)). That rests on Sleeper's
answers having been seen to list a claim under the week it was made in, since its
documentation does not say. From the same day a player stops counting for the team that got
him from the first week whose first game kicked off after it let him go, whatever week Sleeper
lists that move under ([#308](https://github.com/JustinGOrefice/SportsTools/issues/308)), which
rests on how Sleeper was seen to list moves too. Phase 4 records all three under the end of the
season.

A further feature, asked for by the owner on 2026-12-11 and built on 2026-12-24, as the next
part records:

- **Draft day against today.** Each pick's worth on draft day set against its worth now.
  The going rate only counts the points already scored. This would say what a pick's
  place in the draft made the player worth then and what he is worth today, for the
  rest of this season and, in a keeper or dynasty league, beyond it, so the picks that
  have risen and the ones that have fallen stand out. It needs a value for each player
  today, which `values/` gives since 2026-12-17
  ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), and a value for each
  pick on draft day, which the draft order itself or a rating made before the season can
  give. It would also supply the decision as it stood on draft day, which the review
  leaves out now.

Worth today in the reviews was built on 2026-12-24
([#250](https://github.com/JustinGOrefice/SportsTools/issues/250), part of
[#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), in `review/today.py`, for
`review draft`, `review trades` and their tabs:

- **What a player is worth today** is his value from `values/`: over a replacement player for
  the rest of this season, and in a dynasty league for the seasons after it too. Once a dynasty
  league's season is over, only the seasons after it count, as in the values. A player with no
  value, such as one with no projection or at a position the league does not start, is shown
  without one and counts for nothing.
- **Draft day.** In a dynasty league's rookie draft, a draft its rosters carried into with ten
  rounds or fewer, a pick is worth what `values/rookies.py` says rookies taken with its number
  go on to add. In any other draft the draft order gives it: the Nth player taken at a position
  is set against the Nth most valuable player at that position today, so his place said what he
  would be worth and his own value says what he is. Both are on today's scale. No rating made
  before the season is used, because none is approved; the draft's own order stands in for one.
- **The draft review** adds a table of the owner's picks on draft day and today, with the
  change, and a line that adds up the picks with both and names the one that rose most and the
  one that fell most. A keeper takes no place and is left out of the players the places are
  set against, since he was never on the board.
- **Players already rostered.** In a dynasty league whose rosters carried over into a draft of
  more than ten rounds, the players already on a team as it began were not on the board
  either, so they are left out of the ranking too, as keepers are, unless the draft took them
  (built on 2026-12-24, [#256](https://github.com/JustinGOrefice/SportsTools/issues/256)).
  They are the previous season's league's rosters, which Sleeper names by its documented
  `previous_league_id`, with the reserve and taxi lists, changed by the renewed league's adds
  and drops that went through before the draft began. Those are read from the renewed
  league's week 1 of transactions, taken to list the moves made before the season, which
  could not be checked on a renewed league. The players taken in any of the league's drafts
  that ended before this one began are left out too, such as a rookie draft held before a
  draft for veterans, unless a team dropped them before it began. A rookie draft that goes by
  the rookie pick worth, with the later seasons counted in full, needs none of this; one that
  falls back on the places gets it too.
- **The trade review** adds each player's worth today as a column, each side's worth today and
  who came out ahead by it, and the same for a league's trades together. A pick still to be used
  is worth its value as a rookie pick, the average over its round until its place is known,
  shown with the least and the most it can be. It counts what changed hands in the trade,
  wherever the players and picks are now, and a player released to make room counts among what
  was given up.
- **When.** The worth today is read from the projections of the week it is, as `values` reads
  them, for the season under way, or, until the next one begins, for the season just over. A
  review of any other season says that it has none.
- **Weeks already played.** A rookie pick's draft-day worth counts his whole career, and his
  worth today leaves out the weeks he has already played. That is as intended, as the owner
  agreed on 2026-12-24: past weeks have no worth to come, so a pick is measured by what it
  can still bring.

Not done: the decision as it stood on draft day still needs a rating made before the season;
a renewed dynasty league is reviewed in its old league, whose picks Sleeper may not
update after the renewal, which could not be checked before one; and the worth today is not
kept, so nothing says how it moved since an earlier review.

### Player values

[#1](https://github.com/JustinGOrefice/SportsTools/issues/1). The owner chose on
2026-12-17 to value players for the rest of this season above a replacement player, and to
add their worth in later seasons, from age curves fitted on past seasons, for the dynasty
league.

Built on 2026-12-17 in `src/sportstools/values/`, with `sportstools values` to show it:

- A player's value is the expected points he scores from the current week to the league's
  last week of playoffs, minus the replacement player's at his position over the same weeks.
- The replacement player is the best one the league leaves out of its lineups when every
  team fills every starting slot: the slots that take one position first, then the flex
  slots, the narrowest first, each with the best player left at any position it takes.
- Each league's scoring, starting slots and number of teams go in. Byes, and this week's
  out or doubtful, count nothing; injured reserve counts nothing in any week.

Then, also on 2026-12-17, worth in later seasons for the dynasty league:

- In a league of Sleeper's type 2, a player's value adds the seasons he is projected to
  play after this one. Each season carries forward his points a game if he plays, as
  projected now, by the growth at his position and age, and the chance that he still plays
  by the survival there, and counts that chance times the points a game he adds over the
  replacement player's, in the share of the season's games players at his position and age
  went on to play, or nothing when he would not start. Later seasons are not discounted. His projected seasons, the sum of those chances, run to the oldest
  age at which a player at his position had a season that counts (QB 45, RB 37, WR 41,
  TE 37, K 47). `--seasons N` caps the seasons counted. His age is his age as the season
  started, from Sleeper's birth date, the age the curves are indexed by; Sleeper's age
  today stands in when there is no birth date, and a player with neither has no later
  value.
- The age curves (`values/ages.py`, `values/curves.py`) are fitted on nflverse's regular
  seasons from 1999 to 2025, over every player-season of at least 6 games and 5 half-PPR
  points a game, each age pooled with the ages either side. Survival is the share, weighted
  by points a game, who played the next season; growth is next season's points a game
  played over this season's points a game among them, carried from season to season; and
  availability is the share of their team's games they played next season, weighted by
  their points a game then, taken once in each season so missed games are not counted again
  the next. Only the ages with at least 40
  player-seasons of their own are kept (QB 22-34, RB 21-31, WR 21-33, TE 22-29, K 23-32);
  a younger player takes the youngest, and the older player-seasons are pooled into one
  row for every older age (QB 35+, 114; RB 32+, 53; WR 34+, 77; TE 30+, 122; K 33+, 213).
  `sportstools age-curves` fits them again and prints each age's sample and standard error.
- The waiver wire in a dynasty league counts the target's later value less the drop's: the
  drop is the player who costs least now and later together among the moves worth listing
  (a cheaper drop that leaves no clear gain is passed over, and the reason says so), a move
  that costs more later than it adds now is left out, and the targets are ranked by both
  ([#82](https://github.com/JustinGOrefice/SportsTools/issues/82)). A player who does not
  clearly add points this season is suggested as a stash when the move adds at least 60
  points this season and after it together. That was 17, a point a game over a 17-game season,
  until later values came to count a spread on 2026-12-27, as recorded below. The checks here are
  of the 17 and the values before the spread. Checked
  on 2005-2015 with curves fitted only on the seasons before each one (valued at week 8,
  12 teams, the five seasons after), 63% of such moves of at least 17 paid off (90% range
  56% to 70%), and 68% on 2016-2020 held out; any margin from 10 up had more than half pay
  off, so 17 stayed as a default the seasons support. `scripts/backtest_stash.py` runs that
  check again from nflverse's statistics alone, with `--without-spread` for the values as they
  were then.
- That check valued each player from a season-long rate, his games so far blended with last
  season's. The tool starts from the usage model's projections instead, which lean on his last
  few games. Since 2026-12-23 the script's `--rate` checks with that rate too, on seasons from
  2014, because the model reads snap counts in the season valued and the one before it, and
  nflverse has them from 2013. At first it began at 2013, but nflverse's file of snap counts for
  2012 has no rows. The model was fitted on 2013-2019, so only the seasons after those grade it
  fairly. Neither rate made clearly better calls. Valued at week 8 with 12 teams, moves of at
  least 17 points paid off this often, with the 90% range from drawing whole seasons again and
  the free agents behind the pairs:

  | Seasons, and seasons after counted | Season-long rate | Usage model's rate |
  | --- | --- | --- |
  | 2014-2019, five | 60% (50% to 74%) of 1,550 pairs, 32 free agents | 77% (64% to 88%) of 1,222, 25 |
  | 2014-2019, three | 61% (49% to 75%) of 1,550, 32 | 77% (64% to 88%) of 1,221, 25 |
  | 2020-2022 held out, three | 64% (44% to 82%) of 1,065, 23 | 57% (51% to 61%) of 603, 13 |
  | 2020 held out, five | 89% of 490, 10 | 49% of 120, 3 |

  The held-out seasons are too few to confirm the 17-point margin with the usage model's rate.
  Of the 13 free agents, 7 did better than most of the players they were set against, and
  drawing the free agents again in place of the seasons gives 35% to 78%. Valued at weeks 4 and
  13, 60% of 905 pairs and 79% of 881 paid off three seasons on, from 19 and 17 free agents.

  Where the two put a pair of players in opposite orders, the season-long rate was right 52%
  of the time on 2014-2019 (46% to 58%, 1,002 pairs) and 56% on 2020-2022 (46% to 65%, 647),
  three seasons on: a lead too small to tell from chance. It was right 50% and 51% of the time
  at week 4, and 53% and 52% at week 13. What does differ is the size: the usage model's rate
  projects less for the best players, so the values shown lean lower than the season-long check
  says. The top half of the starters on 2020-2022 were projected 56.8 points over three seasons
  against 87.6 scored, where the season-long rate projected 78.2 against 86.3. Which rate the
  tool starts from was not changed, and the owner decided on 2026-12-23 to keep it.
- The owner chose on 2026-12-17 to project how many seasons each player has left rather
  than look a set number ahead, to allow stash picks that truly help, to fit on every
  season since 1999 and to value keeper leagues, where only some players carry over, for
  this season alone. Fitted on 1999-2012 against 2012-2025, ages 22 to 26 agree, and from
  27 on the recent seasons fall off faster for running backs and receivers (an RB at 29:
  0.61 then 0.46; a WR at 30: 0.74 then 0.56).

The web app's Values tab followed on 2026-12-20
([#178](https://github.com/JustinGOrefice/SportsTools/issues/178)), as Phase 4 records.

Values and trades between seasons were built on 2026-12-23
([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)). Until then a dynasty league
had none after week 18:

- They count only the seasons after the one just played, from the week after the league's last
  week of playoffs, or after week 18 where its settings do not say when that is (since
  2026-12-25 from week 18, as Phase 4 records under the end of the season). They end once
  the next season's week 1 is the week looked at, for the leagues renewed by then. A dynasty
  league not renewed yet is still read as its season left it. A renewed one is read as the new
  league, where its trades are made from then on. That takes it that Sleeper carries the rosters
  over as a league is renewed, which could not be checked before one is: with empty rosters
  every player would show as a free agent. Any other league says that its season is over.
- Each player starts from the usage model's rate, which the owner decided that day later values
  keep. Taking it between seasons from his games before week 18, against an average opponent,
  with no betting line and nobody absent, was Claude's choice while building. Leaving week 18
  out was measured on nflverse's seasons, on players near the starters of a 12-team league,
  by how far the rate was from the points a game each scored the next season (the root of
  the mean square, in half-PPR points):

  | Seasons | Player-seasons | After every game | Before week 18 (17 until 2020) | Before it, with its opponent and line |
  | --- | --- | --- | --- | --- |
  | 2013-2019, which the model was fitted on | 1,055 | 3.59 | 3.57 | 3.73 |
  | 2020-2024 | 804 | 3.65 | 3.60 | 3.69 |
  | Starters rested in the last week, 2013-2024 | 103 | 4.11 | 3.68 | 3.97 |

  The last week's games made the squared miss worse by 0.24 in all (90% range 0.07 to 0.44),
  though on 2013-2019 alone the range takes in zero. Most of that is the starters rested in it:
  with that week counted they were put 1.6 points a game too low. That was scratch code that is
  not kept. It ran while the library mapped only the Rams' LA (see "Teams that have moved" in
  Phase 7), so unless it mapped the old names itself, the rows that take in 2013-2019, and the
  2020-2024 row, whose 2020 rates read 2019's games as history, may have left out some of the
  Rams', Chargers' and Raiders' players or games. That was not checked.
- A player with no NFL team keeps his rate, marked as unsigned, as the owner decided, until the
  next season begins. Sleeper's list does not tell a player who has retired from one who is
  unsigned, so one who played no game in the last season either is given no value. The league's
  free agents with no NFL team count toward the replacement player too: without them his points
  would fall as teams let players go in March, and everyone's value would rise.
- Ages stay those of the season just played until the next one's weeks are counted. Injured
  reserve takes nothing off.
- A trade is worth making when it adds at least 60 points over the seasons counted (17 until
  2026-12-27). No lineup is
  looked at, a player with no value here is never the drop, and a spot a trade frees counts for
  nothing.
- Values are not to jump for no reason, so the steps were measured on three made-up seasons, on
  the 100 most valuable players of a 12-team league, whose later value was 44 points on average.
  From week 17 to week 18 it moved by 17 on average, and up in all by 2. Most of that, 13, is
  that week 17's opponent, betting line and absences are no longer in the rate, and 11 is week
  17's own games, the two partly against each other. From week 18 to the day after it, through a
  renewal and with one player in 29 let go by his NFL team, nothing moved. With week 1 of 2027
  as the start, the total moved by 50: the new season's weeks and ages count, and so do the last
  games of 2026. The made-up lines and scores vary more than real ones.

What a rookie pick is worth was measured on 2026-12-23, in `values/rookies.py`, with
`scripts/rookie_picks.py` to fit and check it. The values and the trade analyzer have used it
since the same day, as the next part records.

- It takes every quarterback, running back, receiver and tight end drafted from 1999 to 2025
  (63 to 88 a class), whether or not he ever played, and what each added over a replacement
  player in every season to 2025. At each position that falls away with the NFL pick he was
  taken with. The league's Nth pick is the Nth best prospect of an average class by position
  and NFL pick, so how many players the league starts at each position decides both who
  goes first and what he adds. Supplemental draft picks are left out, and nflverse's player
  table lacks some players drafted before 2008, as "What it cannot say" below records.
- Fitted on the seasons to 2013 and checked on the drafts of 2014 to 2021, five seasons each:
  with 8 teams and two QB slots the first two picks were said to add 143 points and added 170
  (90% range 115 to 223), the 3rd and 4th 83 and 51, the 5th to 8th 56 and 55, the 9th to 16th
  32 and 53, and the 17th to 32nd 14 and 14. The top of the draft moves most with the classes
  it is fitted on. With the first draft held out moved from 2007 to 2018, what the first two
  picks were said to add came out from 27% too low to 67% too high with 8 teams, and from 29%
  too low to 50% too high with 12.
- A player's later value is not quite what he goes on to add, so a pick gets the later value of
  the players who added as much as its rookies do. Until 2026-12-27 later values leaned low and
  counted no spread, and the scale put the last picks of a draft at next to nothing: a player given
  no later value went on to add 29 points on average. With the spread it was fitted again, on the
  same players and seasons. What a rookie adds did not change. Players valued as a season ended
  went on to add this much in their careers:

  | League | Later value, and the points added |
  | --- | --- |
  | 8 teams, two QB slots | 8: 1, 18: 8, 37: 22, 70: 66, 136: 162, 271: 259 |
  | 12 teams, one QB slot | 7: 1, 18: 10, 36: 26, 70: 72, 139: 188, 275: 304 |
  | 12 teams, SUPER_FLEX | 7: 2, 18: 10, 36: 33, 71: 85, 140: 220, 283: 362 |

  Below its first point the scale falls away to nothing in proportion.
- Each league has a scale of its own. This was chosen on the later values as they were before the
  spread, and was not measured again. One scale for the three together put the first pick with
  8 teams at 125, where that league's own players said 217. Tried on the drafts held out from
  each year from 2010 to 2017, the league's own scale was off by about 4% less with 8 teams, by
  the square of the miss, and by about as much as the shared one with 12. For each of those
  years both scales were fitted on the players valued before its draft, as the check fits them,
  and set against what the players valued as each season from the one before it to 2020 ended
  went on to add in the next five. Summed over the eight years, the own scale's squared miss was
  0.961 of the shared one's with 8 teams, and 0.999 and 1.006 with 12. That was measured with
  the script's own functions, in scratch code. This said 7% at first, from scratch code that is
  not kept, and none of the readings tried since gives that. A group needs 40 player-seasons, as an
  age does in the age curves, so the last one was everyone given more than 150 points: 65
  player-seasons with 8 teams, and 143 and 178 with 12. With the spread it is everyone given more
  than 200: 151, 238 and 271. This was chosen on the same held-out
  drafts, with scratch code that is not kept, so the checks of the scale flatter it a little.
- The scale held least well for the best players. On the drafts of 2014 to 2021 those given more
  than 200 points added 43 to 53 less than it says, and those given 100 to 200 added 31 to 40 less,
  so the first picks may be worth more than shown. Running backs, receivers and tight ends given
  more than 10 points added 10 to 32 less than it says. Quarterbacks added 7 more with 8 teams and
  17 more with SUPER_FLEX, and 8 less with 12 teams and one QB slot. So in a league that starts two
  a pick looks a little too dear beside a quarterback, and beside the others it looks too cheap.
- A pick and a player within 60 points of each other on the scale came out with the pick a little
  ahead: it added 10 more with 8 teams (90% range 1 to 22), 23 more (11 to 39) and 25 more (11 to
  44) with 12. That is the first twelve picks, which added 29 to 70 more than such a player, so they
  look too cheap. Picks from the 13th on came out level: 2 less, 11 more and 4 more, with zero
  inside each range. Before the spread they had added 32 to 56 less than the player, clear of zero
  in every league, because the scale put them at next to nothing beside players who counted too
  little as well.
- Giving a player for a pick put 60 to 120 points above him paid off 71% to 80% of the time, and
  giving a pick for a player put 60 to 120 above it 67% of the time in every league.
- Each pick's worth as a later value, with its 90% range from drawing the classes and seasons
  1,000 times:

  | Pick | 8 teams, two QB slots | 12 teams, one QB slot | 12 teams, SUPER_FLEX |
  | --- | --- | --- | --- |
  | 1 | 271 or more (from 213) | 275 or more (from 258) | 283 or more (from 244) |
  | 2 | 184 (133 to 256) | 220 (168 to 275) | 236 (182 to 287) |
  | 3 | 132 (112 to 181) | 156 (129 to 197) | 188 (140 to 247) |
  | 4 | 116 (100 to 137) | 129 (114 to 155) | 152 (126 to 195) |
  | 6 | 94 (83 to 107) | 108 (97 to 122) | 120 (106 to 134) |
  | 8 | 80 (70 to 90) | 95 (85 to 105) | 102 (91 to 111) |
  | 12 | 63 (56 to 71) | 78 (70 to 85) | 79 (72 to 85) |
  | 16 | 52 (47 to 58) | 66 (58 to 72) | 65 (58 to 72) |
  | 24 | 41 (36 to 45) | 49 (43 to 54) | 47 (41 to 52) |

  The picks after the second round come out at 30 to 50 points, about what a running back, receiver
  or tight end at the replacement level has at 24 to 26. The ranges
  are for the average and not for one rookie: 55% of those taken around the 8th pick there
  added nothing in their first five seasons, and 17% of those around the first. The first pick
  is the least sure. Its rookies add as much as the best players do or more, and the scale
  can't say how much more they are worth. Before the spread, with the players over 300 points kept
  apart, it came out at 250 with 8 teams in place of 217, on 7 player-seasons, with a 90% range of
  about 92 to 456 from drawing the classes and seasons again 1,000 times. That was scratch code that
  is not kept.
- What it cannot say. nflverse's player table lacks about one drafted player in nine from
  1999 to 2007, at every position: none of the first 32 picks, 4% of the 33rd to 128th and more
  after that. They most likely never played, so late picks may be worth a little less. A
  supplemental draft pick has no number through the draft. The table gives the six of 2002 to
  2007 pick 1 of the round they were taken in: each matches a supplemental pick on its year,
  team, round and position, and none is in nflverse's list of draft picks. It gives those of
  1999 and 2009 to 2019 no draft year, as if not drafted. The six are left out too, as the
  players not drafted are: the first fit took one of them, a running back, as the first pick of
  his draft. A manager who knows more than position and NFL pick may do better, which would
  take a source of rookie rankings to measure, and none is approved.
  Quarterbacks rest on a few long careers: over a quarter of what they added came after their
  tenth season, which matters most in a league that starts two. Scoring is half a point a
  catch, and the worth is for a whole career, so it does not go with `--seasons N`.
- The scales were fitted on players valued from a season-long rate as the season ended. Valued
  at week 8 from the usage model's rate instead, on 2013-2024, players of the three leagues
  together given about the same later value, up to 300 points, went on to add within about 15%
  of the same points (too few were given more to say). That was scratch code that is not kept, run
  before the spread and not since.
  If the rate the tool starts from changes, run the script's check again.

Rookie picks in the values and the trade analyzer were built on 2026-12-23
([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), in `values/picks.py` and
`trades/picks.py`, for dynasty leagues alone:

- **Which picks a team holds.** Sleeper's documented `traded_picks` call lists only the picks
  that changed hands, each with the roster it began with and the one that has it now, so every
  other pick is its first owner's. It goes on listing those of drafts already held, which are
  left out. The next three drafts are counted, and any later one a team has a traded pick of.
  The next draft is the league's own season's until that is complete, or until the season's
  first game has kicked off whatever Sleeper lists. Picks already made in a draft under way are
  left out, which takes a call for that draft's picks.
- **How many rounds.** Sleeper sends the number in a league's settings and does not document it,
  so it is read as something that may be missing. The owner chose on 2026-12-23 to keep using
  it, since the call it comes from is documented. Without it the league's latest draft of ten
  rounds or fewer gives it, and with neither no pick is valued and the values say why. Ten is a
  judgement: a league's first draft fills whole rosters, and a rookie draft has a few rounds.
- **A pick's number** in the draft is known once the draft's order is set, in a linear draft or
  a snake one, which turns round in the even rounds. Until then a pick of a later draft counts
  the plain average over its round, shown with the least and the most it could be: in an
  8-team league with two QB slots a first is worth 134 on average and from 80 to 271 by its
  place. In a trade the owner can say where they expect one to fall instead, as `2027 1.03`.
- **Where the next draft's picks are likely to fall** was added on 2026-12-25
  ([#271](https://github.com/JustinGOrefice/SportsTools/issues/271)). Until its order is set,
  the next draft is taken to go in the reverse of the regular season's standings, ranked as
  `playoffs` ranks them: by record, then points scored. A snake draft turns round in the even
  rounds, and one Sleeper does not list yet goes as the league's latest rookie draft went. Sleeper doesn't document how a league
  sets its rookie draft's order, so this is an assumption, and a league that orders its draft
  another way (by its playoffs, by points or by a lottery) is not followed. Each pick counts
  every place its first team may finish in, by its chance. Once the regular season is over the
  places come from its final standings, where only teams level on both record and points share
  places. Until then they come from playing out the weeks left, as the race to the playoffs
  does (`lineup/race.py`, `finish_chances`). Before a season begins, a renewed league's draft
  takes the previous season's final standings when its rosters are the same ones. Where the
  standings can't be read, because the results don't add up to the weeks played, a week's
  games aren't all paired, or the teams changed, the pick counts its round's plain average.
- **Later drafts are not discounted**, because later seasons are not. A pick three drafts away
  counts like one in the next, and the notes say so.
- **A pick's worth uses the league's own replacement players** by points a game, the ones its
  players' later values go by, in season and after it. The players' values, their order and the
  waiver targets are as they were.
- **In a trade** a pick changes only what is counted after this season. It takes no roster
  spot, joins no lineup and is never the drop, and the verdict's rules are the ones there were.
  A trade can be of picks alone. A pick named must be held by the side that gives it.
- **How a pick is typed.** `2027 1st`, `2027 round 1` or `2027 1.03`, with `from` and a team's
  name for one from another team where the team holds more than one of the round. Without a
  team it is the team's own pick where it still has it, as the values list that pick. A pick to
  get with no player beside it is looked for on every other team, where `2027 1st` fits each
  2027 first they have, so it needs its team where there is more than one. Whatever begins with
  four digits and a space is read as a pick, which no player's name or Sleeper id does. The web
  app sends an id, such as `pick-2027-1-4`.
- **Where there is none.** With `--seasons N` no pick has a value, because what is measured is a
  whole career. An auction has no picks. The draft that begins a new league is not a rookie
  draft. Each says so in words. When Sleeper's picks cannot be read the report stops, as it does
  for the rosters: a team shown without its picks would look as if it had none.
- It was run against the owner's dynasty league the same day, in season with no draft order
  set, and the holder of each pick traded this season is the one its trades give. Not checked: a
  draft whose order is set, for which the board's columns Sleeper gives are taken to agree with
  its draft order, and the snake drafts that turn round a second time in the third round, whose
  places from that round on would come out reversed.

A drafted rookie who has yet to play was given his pick's worth on 2026-12-25
([#274](https://github.com/JustinGOrefice/SportsTools/issues/274)). A player has no points a
game until he plays, so the day after a rookie draft its first pick's player counted nothing.
Now, in a dynasty league, a player in his first NFL season by Sleeper's list who has no NFL
game yet, and was taken in one of the league's completed rookie drafts, counts, after this
season, what `rookies.py` gives that pick by its number in the draft, and nothing this season
(`worth.with_drafted`). The drafts are those the
draft review calls rookie drafts: a renewed dynasty league's, of ten rounds or fewer. A keeper's
pick and an auction are left out, and so is every rookie when only some later seasons count.
Once he plays a game, he is valued from his points a game, however few games that rests on.
The values, the trade analyzer, the waiver wire's drops and the reviews all take the figure.
Only the league's own drafts are read, so a rookie taken before the league was last renewed
who has still not played counts nothing.

A player on injured reserve was counted from the week he may return on 2026-12-26
([#320](https://github.com/JustinGOrefice/SportsTools/issues/320)). Until then he counted
nothing in any week of the values, though the waiver wire counted a free agent on it from the
first week he may play (#144). Now a player whom nflverse's weekly rosters show going on
injured reserve this season, and whom Sleeper still lists as IR, rostered or not, counts as
the waiver wire counts him: each week from the first he may play at his projection times the
chance that he has come back by then, from `waivers/returns.py`. His points a game, which the
later seasons start from, stay his projection in full. The values mark him with that week and
his chance to be back by the last week shown. The trade analyzer shows the same value, and since
[#365](https://github.com/JustinGOrefice/SportsTools/issues/365) its lineups count such a player
on either team the same way (Phase 3).

Since 2026-12-31 the values leave out the weeks that can no longer bring the owner's team first,
second or third place ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)), as
Phase 3 records with the waiver wire's.

Since 2027-01-02 they count only the weeks to come, as the owner chose that day
([#576](https://github.com/JustinGOrefice/SportsTools/issues/576)): this week counts for a player
until his game kicks off and not after, in `values`, the trade analyzer, the draft board and the
reviews' worth today. Until then a player who had played on Thursday kept the week in his value
until Sleeper moved on. One who has played for a team that has let him go since counts as having
played (`weekly._have_played`). A player's points a game still take the week in, so what he is
worth after this season does not change. Once the last week's every game has kicked off a dynasty
league gets the later seasons alone, and any other the reason, as when no week counts for the
team (`Out.KICKED_OFF`). While a draft is followed, by `draft --watch` or on the Draft page, its
values are worked out again once a game of the week has kicked off
([#589](https://github.com/JustinGOrefice/SportsTools/issues/589)).

A player yet to play is set against the replacement level from before the week's first kickoff,
and one who has played against the level over the weeks after this. With one level for both,
worked out over what each player has left, a starter in a made-up league of 12 teams worth 18.0
over three weeks came out at 0.0 on Thursday night and 12.0 after the week, and a quarterback who
played on Monday went from 8.4 before the week to 28.7 on Sunday night and 5.6 after it.

Since 2027-01-02 a player who is ruled out is set against the level from the first week he may
play on, as the owner approved that day
([#588](https://github.com/JustinGOrefice/SportsTools/issues/588)), so nothing moves for one who
sits this week out when his NFL team plays. Until then the weeks he misses were in the level, this
one until that kickoff, and each cost him a replacement player's points. Of four made-up receivers
worth 15, 14, 13 and 12 a week, two of whom start, the best was worth -6 over three weeks when
listed Out for the first, and is worth +4 now. One who is ruled out of every week left is worth
nothing this season, where he was worth less than nothing. The draft board lists him last all the
same, unless a later season makes him worth something.

A bye is left as it was. Over 12 made-up seasons with byes in weeks 5 to 14, values were set against
what each player adds over the replacement player's points a game in the games he plays. The values'
average error in points, with nobody else hurt:

| | This week in the level | Left out of it |
|---|---|---|
| Listed Out, weeks 1 to 17 | -11.6 | 0.0 |
| On a bye, weeks 5 to 7 | -1.4 | +9.6 |
| On a bye, weeks 8 to 10 | -4.3 | +6.4 |
| On a bye, weeks 11 to 13 | -8.0 | +2.4 |
| On a bye, week 14 | -10.3 | 0.0 |

While the replacement player's own bye is to come the level has lost a week to it already, so
leaving out a second is too much. Only from about week 11 on would it be nearer. A player listed Out
during his team's bye counts as a fit one on a bye does.

Later values came to count how far a player may score from his expected rate on 2026-12-27
([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), in `values/ages.py` and
`values/worth.py`. Until then a later season counted only what his expected rate adds, so a player
expected just under the replacement player counted nothing. A good season of his would add points,
though, and a bad one costs none, since somebody else starts. On 2016-2020 held out, the top half
of the starters were said to add 76.9 points over the five seasons after and added 114.0, and the
rest of the starters 6.6 and 41.2.

- **What a season counts now.** His rate is spread in a normal curve around the one the age curves
  carry him to. The season counts the average of what he adds over the replacement player, where
  scoring less counts as nothing, times the chance that he still plays and the games he plays. The
  width is how far players ended from the rate carried to them (the root of the mean square,
  weighted by the games they played), at each position, one to five seasons on. The fifth stands
  for the later ones. It is kept as a share of the replacement player's rate, so it goes with each
  league's scoring. `sportstools age-curves` prints it beside the rest.
- **Kickers' is another measure.** They got none at first: they were already said to add 57 to 69
  points and added 17 to 21, and with a spread like the others' they would be said to add 82 to 93.
  That was before their harder pull of the same day
  ([#349](https://github.com/JustinGOrefice/SportsTools/issues/349)), with which they were said to
  add too little. Since 2026-12-28 they have a small one, from how far their projections moved and
  not their scores ("Kickers" in Phase 7).
- **Why the spread tried on 2026-12-17 was turned down.** A stash or drop call of at least 30 points
  paid off about half the time with it, 51% on 2005-2015 and 48% on 2016-2020 held out, against 74%
  and 80% without it, so the owner chose to leave it out. Two things in that comparison were unfair
  to it. A spread makes every difference between two players larger, so at the same 30 points about
  six times as many calls are made (10,147 pairs against 1,745 on 2005-2015 with today's), and the
  calls added are the close ones. And a call where neither player ever added anything counted as one
  that failed. Those are a third of the calls at 30 points with a spread, while the share where the
  player given up added more, which is what a bad call costs, was 14% against 12%.
- **At about as many calls, they are as good.** So the margin went from 17 to 60, which leaves about
  as many calls as 17 did. The share that paid off, the share lost and the free agents behind the
  pairs, valued at week 8 with 12 teams and five seasons on unless the row says otherwise:

  | Seasons and rate | Without the spread, at 17 | With it, at 60 |
  | --- | --- | --- |
  | 2005-2015, season-long rate | 63% (56% to 70%), 16% lost, 73 | 68% (63% to 73%), 9% lost, 175 |
  | 2016-2020 held out, season-long rate | 68% (50% to 84%), 12% lost, 33 | 66% (57% to 76%), 7% lost, 96 |
  | 2014-2020, usage model's rate | 75%, 12% lost, 28 | 76%, 7% lost, 107 |
  | The same, valued at week 4 | 67%, 13% lost, 37 | 71%, 7% lost, 98 |
  | The same, valued at week 13 | 78%, 12% lost, 32 | 78%, 8% lost, 109 |
  | 2014-2022, usage model's rate, three seasons on | 71%, 11% lost, 38 | 86%, 6% lost, 44 |

  The rows with the usage model's rate take in 2014-2019, which that model was fitted on. Then
  exactly as many calls were compared, the ones with the largest edges each way, as many as there
  were without the spread at 17 points and at 30, over the same six rows. The share lost fell in
  all twelve comparisons, by 3 to 7 points in 100, clear of zero in each when whole seasons are
  drawn again. The share that paid off rose in nine and fell in three. One of the falls is clear
  of zero: the 557 calls at 30 points on 2016-2020 held out, 76% against the 80% above (90% range
  of the change -9 to -1), from 35 free agents against 11. On 2005-2015 the same comparison gives
  78% against 74% (-4 to +12). So the calls are about as good, and the case for the change is the
  size of the values. The comparison of equal numbers was scratch code that is not kept.
- **The order of the players is better too.** Of two players at one position who did not add the
  same, the one with the higher later value added more 75% of the time on 2005-2015 and 77% on
  2016-2020, against 71% and 73% before. Two players with the same later value count half.
- **What they add, five seasons on,** in points over the replacement player. Added counts every
  team game, with nothing for the ones he missed. The values count the games he plays, since
  somebody else starts in the rest, so the last column is the one to set them against:

  | Seasons | Ranks at the position | Said before | Said now | Added | Added in the games he played |
  | --- | --- | --- | --- | --- | --- |
  | 2005-2015 | Top half of the starters | 92.7 | 153.3 | 132.6 | 155.5 |
  | | The rest of the starters | 8.4 | 67.5 | 54.9 | 67.0 |
  | | As many again past them | 0.0 | 30.2 | 21.7 | 27.6 |
  | 2016-2020 held out | Top half of the starters | 76.9 | 134.4 | 114.0 | 145.6 |
  | | The rest of the starters | 6.6 | 57.2 | 41.2 | 55.9 |
  | | As many again past them | 0.0 | 27.3 | 17.4 | 23.5 |

  From the usage model's rate, which the tool starts from, the three were said to add 116.7, 56.0
  and 28.2 on 2014-2019 and added 148.3, 62.3 and 27.8 in the games they played. The values came
  closer too in standard and full-point scoring, in leagues two thirds and four thirds the size,
  with two quarterbacks, and for each season from one to ten years on. Among individual defenders
  the best linemen stay low (39 said, 59 added), and the best linebackers went from too low to
  too high (20 said before and 44 now, 32 added). Those last checks were scratch code that is not
  kept. `scripts/backtest_stash.py` runs the rest.
- **What it changes.** Everyone near the replacement level has a later value now: a running back,
  receiver or tight end level with him has 29 to 55 points at 24 to 26, where he had none. One
  who scores twice as much gains 54 to 81 at those ages, a receiver of 24 going from 209 to 290,
  so the best players stand less far ahead of the rest in proportion. Rookie picks are worth
  more, by the scale fitted again above. The same 60 points are the margin of a trade that adds
  nothing clear this season, and of a trade between seasons. With `--seasons N` fewer seasons are
  counted and the margin stays at 60, so fewer stashes are listed.
- **The draft board** takes a kicker's and an individual defender's later value from here, so a
  defender's is larger, and since 2026-12-28 a kicker's is too. The forecast for the other
  positions was fitted on its own and is as it was. In its check below the order called Plain,
  which uses these values, drafts startups a little better than it did (5, 4 and 1 points a pick),
  so the forecast's gains there are that much smaller.

Still to do:

- Quarterbacks' later values run low in a league with two quarterback slots, and may with one. What
  was found is below. On 2026-12-31 the owner chose to change nothing until the age curves are fitted
  again with the 2026 season, and to try the steps by the games played then
  ([#403](https://github.com/JustinGOrefice/SportsTools/issues/403)).
- A pick takes no roster spot in the figures, and the rookie taken with it will. Late picks are
  worth 30 to 50 points each now where they were worth next to nothing, so several of them in one
  trade add up to more than a full roster could use. The notes under the picks say so.
- Growth is fitted on players picked by one season's scoring, so each season's step holds
  some regression to the mean. Fitting each season ahead from now instead overshot the top
  half of the starters on 2016-2020 (134.5 projected against 114.0), so the step is carried
  from season to season.

Quarterbacks' later values were measured again on 2026-12-31
([#403](https://github.com/JustinGOrefice/SportsTools/issues/403)), with
`scripts/quarterback_later.py`. They were on record here as a third too low: the top half of the
starters said to add 108 points in five seasons, and adding 165 in the games they played. No value
in use changed. The figures are for that top half, valued at week 8 at half a point a catch. Ranges
are 90%, with players and seasons drawn again, and are of what was added less what was said. What
was added is counted over two replacement players: the one of the week a player was valued, and
each later season's own.

- **With two quarterback slots the values are low. With one it is not clear.** With the curves
  fitted again before each season, so that none saw the season it valued, from the season-long rate:

  | League | Valued in | Said | Added, over the week's | Added, over each season's own |
  | --- | --- | --- | --- | --- |
  | 12 teams, one QB slot | 2010 to 2020 | 108 | 165 (-14 to +132) | 131 (-25 to +70) |
  | | 2010 to 2015 | 98 | 214 (+32 to +205) | 141 (-21 to +101) |
  | 8 teams, two QB slots | 2010 to 2020 | 113 | 197 (+14 to +153) | 167 (+2 to +105) |
  | | 2010 to 2015 | 104 | 242 (+56 to +221) | 166 (-1 to +121) |

  The first row is the figure on record. It is of 2010 to 2020, and not of 2005 to 2015 as this file
  said, since before 2010 no age has enough quarterbacks for a curve. With 12 teams 2010 and 2011
  hold 69% of that gap, and 68% of the one over each season's own. With 8 teams they hold 53% and
  38%, and without them the gaps are still 48 (-9 to +99) and 41 (-7 to +87).
- **2016 to 2020 alone is too short to tell.** With the curves fitted to 2015:

  | Valued from | League | Said | Added, over the week's | Added, over each season's own |
  | --- | --- | --- | --- | --- |
  | Season-long rate | 12 teams, one QB slot | 126 | 107 (-80 to +51) | 118 (-55 to +44) |
  | | 8 teams, two QB slots | 129 | 143 (-50 to +82) | 168 (-26 to +110) |
  | Usage model's rate | 12 teams, one QB slot | 98 | 124 (-32 to +80) | 110 (-33 to +54) |
  | | 8 teams, two QB slots | 102 | 139 (-21 to +97) | 147 (-10 to +106) |

  Each row is 30 or 40 player-seasons of 15 to 23 men, and three of them added 34% to 54% of it.
  The tool starts from the usage model's rate. That model was fitted on 2013 to 2019, so in its rows
  only the age curves are held out.
- **Four of the 40 ranges drawn for quarterbacks with those curves are clear of zero, all with 8
  teams and all low.** Ten were drawn for each rate and league. Starters of 29 or older added more
  than was said by 60 (+11 to +111) and 53 (+10 to +99) from the usage model's rate, and by 45 (+2
  to +90) over each season's own from the season-long one. The top half over three seasons added 40
  more (+6 to +81) over each season's own, from the usage model's rate. A few would be clear by
  chance, but then about as many high as low.
- **The curves in use say a little less still.** They were fitted to 2025 and so have seen these
  seasons, which should flatter them. From the usage model's rate, valued in 2016 to 2020, they say
  90 with 12 teams, where 124 (-19 to +84) and 110 (-24 to +61) were added, and 93 with 8, where 139
  (-7 to +105) and 147 (0 to +117) were. Over three seasons, valued to 2022, they are low by 41 (+5
  to +77) and 46 (+11 to +89) with 8 teams, and by 38 (+4 to +74) and 29 (0 to +63) with 12.
- **With 12 teams the other positions are low from that rate too. With 8 it falls on quarterbacks
  more than on backs and receivers.** With 12 teams, over the week's replacement player and with the
  curves fitted to 2015, running backs were said to add 160 and added 191 (-24 to +87), receivers
  123 and 172 (-1 to +103) and tight ends 88 and 147 (-27 to +156). By the curves in use receivers
  are 65 low there (+15 to +119). With 8 teams, over each season's own and fitted to 2015, backs
  (155 and 157) and receivers (106 and 110) are level, tight ends 53 low (-41 to +145) and
  quarterbacks 45 low.
- **What that does to a trade.** By the curves in use, a starting quarterback added 14 more than the
  starters elsewhere said to add within 60 points of him with 12 teams (-28 to +60), and 19 more
  with 8 (-19 to +58). Over each season's own it is 2 (-36 to +51) and 38 (-7 to +90).
- **Where the gap on record came from.** Of its 57 points with 12 teams, 42 are the replacement
  quarterback, who scored 13.6 points a game in 2006 to 2010 and 18.0 in 2016 to 2020, while the
  other positions' moved by about half a point. The chance to play on is 14 and the games played 12.
  The rate carried forward was too low, for 67, and the spread around it too wide, for -78. Those
  two go together, since the spread is fitted as the whole miss. The rate is low because each yearly
  step counts a man with one game in relief as much as a starter: a quarterback's next season is
  0.90 of this one that way and 0.97 by the games played, and the other positions' differ by 0.02 to
  0.04. With 8 teams the 84 points split much alike: 39, 17, 14, 83 and -69. On 2016 to 2020, fitted
  to 2015, the replacement player is 8 with 12 teams, the rate 55 and the spread -96.
- **No correction came closer by more than chance.** Each was fitted to 2015 and tried on 2016 to
  2020 from the season-long rate. The miss is the root of the mean square, over all the quarterbacks
  valued, with the range of how much more it is. Here what was added is over the replacement player
  of the week valued:

  | Tried | 12 teams: said (107 added) | Miss | 8 teams: said (143 added) | Miss |
  | --- | --- | --- | --- | --- |
  | As it is | 126 | 85 | 129 | 89 |
  | All of them times 1.35, or 1.54 with 8 teams | 170 | 98 (0 to +27) | 200 | 107 (0 to +38) |
  | All of them times 1.82, or 1.96 with 8 teams | 229 | 126 (+11 to +71) | 254 | 132 (+10 to +75) |
  | A factor of its own from 29 on | 162 | 92 (-2 to +17) | 193 | 101 (-3 to +28) |
  | A wider spread | 165 | 98 (+1 to +27) | 192 | 110 (+5 to +40) |
  | Steps by the games played, the growth alone | 201 | 106 (0 to +44) | 210 | 106 (-3 to +38) |
  | Steps by the games played, growth and games | 173 | 96 (-2 to +26) | 181 | 97 (-4 to +22) |
  | The rise in scoring taken out of the curve | 98 | 82 (-13 to +5) | 102 | 89 (-8 to +6) |

  The first pair of factors puts the starters of 2000 to 2014 right in total over each season's own
  replacement player, and the second pair over the week's. In the games a player is expected to
  play, the tool gives more weight to those who scored more. With the growth alone by games that
  says more points than were kept, so the row after it also counts every player's games alike. From
  the usage model's rate that one said 133 with 12 teams and 139 with 8, where 124 and 139 were
  added, and missed by as much as now. It would go for every position: with 12 teams backs from 178
  to 202 where 182 was added, receivers from 145 to 164 where 168 was, and the first rookie pick
  from 275 to 286. Fitting each season ahead from now said too much. That was scratch code that is
  not kept.
- **Over the longer run they bring the total nearer with 8 teams, and miss by about as much.** Each
  was fitted before every season from 2010 to 2020, from the season-long rate. The steps are by the
  growth and the games, at every position, and the factor is the one for each season's own
  replacement player. In each pair the first is over the week's and the second over each season's
  own. The trades are as many as the values now call at an edge of 60, with no range drawn:

  | League | Tried | Said | Added | Miss | Trades that paid off |
  | --- | --- | --- | --- | --- | --- |
  | 12 teams | As it is | 108 | 165, 131 | 106.0, 84.5 | 69.1%, 73.0% |
  | | One factor | 152 | | 104.2 (-10 to +10), 89.6 (-3 to +15) | 71.9%, 72.5% |
  | | Steps by the games played | 154 | | 103.5 (-11 to +9), 88.9 (-4 to +15) | 72.1%, 73.8% |
  | 8 teams | As it is | 113 | 197, 167 | 115.3, 95.5 | 63.9%, 67.5% |
  | | One factor | 183 | | 111.6 (-16 to +11), 100.0 (-7 to +19) | 70.1%, 71.9% |
  | | Steps by the games played | 163 | | 109.8 (-14 to +4), 95.5 (-7 to +10) | 68.8%, 71.5% |

  With 12 teams both say 20 or so too much over each season's own, where the values now say as much
  too little.
- **On 2016 to 2020 a factor costs trades with 12 teams, and stashes with 8.** From either rate and
  over either replacement player, 1.35 with 12 teams leaves 3 to 5 in 100 fewer trades paying off.
  With 8 teams 1.54 changes them by -2 to +3 in 100: from the usage model's rate they are level over
  the week's (70.1% against 69.8%) and more over each season's own (72.1% against 68.9%). Its
  stashes there pay off 3 to 4 in 100 less often. The steps at every position change both shares by
  less than 2 in 100, over the week's. A factor also misses by more than the steps do for
  quarterbacks, in all twelve comparisons made here and over the longer run, with no range drawn.
- **The draft board says too much on its own count, and that count explains only part of it.** Its
  later seasons are fitted to what a player added with nothing for a game he misses, and its check
  below counts the same way. The values count the games he played. With the board fitted on that
  instead, and nothing else changed, it says 98 with 12 teams of the quarterbacks it had put
  highest, who added 82, and 117 with 8, where they added 90. So it is still 16 and 27 too high,
  where it was 24 and 35: the count is a third of the miss with 12 teams and under a quarter with 8.
  What is left is within chance (-49 to +25, and -60 to +12). Some of it may be that the check is on
  the players the board put highest. On the top half by last season's rate the board fitted that way
  says 83 where 102 was added (-20 to +58), and 119 where 114 was (-52 to +45). The rest is not
  explained. Its drafts start in 2014, too, after the seasons that hold the most of the values' gap.

```bash
uv run python scripts/quarterback_later.py                # the gap, its parts, the ranges
uv run python scripts/quarterback_later.py --rate usage   # from the usage model's rate
uv run python scripts/quarterback_later.py --corrections  # what was tried, and the rookie picks
uv run python scripts/quarterback_later.py --draft-board  # beside the draft board's
```

**How often to fit the curves again.** Asked by the owner on 2026-12-31 and measured that day, on the
starters at the four positions valued at week 8 of 2016 to 2020, five seasons on. Each season was
valued by curves fitted to the season before it, as a fit each year gives, and by older and newer
ones. Newer is a fit with the whole of the season he is valued in, which is more than a fit in the
middle of it could have. The miss is the root of the mean square over each later season's own
replacement player, with the 90% range of how much more it is than with a fit each year:

| The fit ends | 8 teams, two QB slots: miss | 12 teams, one QB slot: miss |
| --- | --- | --- |
| With the season valued | 127.4 (-1.0 to +0.6) | 135.9 (-0.7 to +0.7) |
| The season before, as now | 127.6 | 135.9 |
| Two seasons before | 127.6 (-1.0 to +1.0) | 135.9 (-0.7 to +0.8) |
| Three seasons before | 127.6 (-1.1 to +1.3) | 136.2 (-0.8 to +2.0) |

So a fit more often than each season would not make the values closer. The curves rest on every season
since 1999, and one more moves a starter's value by 3 points on average. Each player's own projection,
which the values start from, is worked out again every week. This was scratch code that is not kept.

The next fit was planned from February 2027, and the owner moved it up to the middle of January that
day. It reads regular seasons alone, and the 2026 one ends on 2027-01-10. The code took a season as
finished from February, and now does from January 12 (`SEASON_OVER_DAY` in `values/fit.py`): every
regular season since 1999 had ended by January 9, and week 18's Sunday is the 10th at the latest.

What a player will score in a season yet to begin was fitted on 2026-12-27, in
`draft/forecast.py`, with `scripts/draft_forecast.py` to fit and check it
([#331](https://github.com/JustinGOrefice/SportsTools/issues/331)). The draft board alone uses it,
until the first game of the season drafted for kicks off, and after that for a player with no game
to go by yet, as the end of this part has it.

- The values rest on a player's last games, so before a season a rookie had none, and a player
  back from a season out had little to go by. The forecast covers quarterbacks, running backs,
  receivers and tight ends, in points a team game, so games missed are counted in it.
- A player who has played goes by three seasons' points a game at weights of 1, 0.5 and 0.25,
  with four games at a rookie's rate mixed in, the share of the games he played, his age past 27,
  having no team, and a new team. One who has not goes by his NFL pick and whether it is his
  first season. The place on the depth chart is added at quarterback, running back and tight end.
- Each season from 2014 to 2025 was forecast by a fit on the seasons before it alone, at half a
  point a catch, with the rosters and depth charts of its opening week, which a draft held in the
  summer does not have. "Plain" is an order by last season's points a game, with four games of the
  season before mixed in and no rookie ranked. It stands in for the values' own order before a
  season: the usage model's rates, run over the same seasons in scratch code that is not kept,
  agreed a little less well with them than it did. The figures in brackets are standard errors, over
  the seasons, or for the startups over the players, since the six seasons each one counts are
  mostly the same as the next one's:

  | Check | Plain | Forecast | Gain |
  | --- | --- | --- | --- |
  | Rank correlation, averaged over the four positions, on a roster | 0.387 | 0.558 | +0.171 (0.026), 12 of 12 seasons |
  | The same without the rookies | 0.446 | 0.577 | +0.131 (0.023), 12 of 12 |
  | Points added by the first 60 names, 12 teams | 2,228 | 2,350 | +122 (47), 9 of 12 |
  | Points added by the first 120 names | 2,847 | 3,018 | +171 (35), 12 of 12 |
  | The first 60 names, set against the forecast with no rookie ranked | 2,305 | 2,350 | +45 (15), 8 of 12 |
  | The first 120 names, set against the same | 2,914 | 3,018 | +104 (22), 12 of 12 |
  | Points a pick over six seasons, first five rounds of a startup, 8 teams with two QB slots | 109 | 124 | +15 (9), 7 of 7 |
  | The same with 12 teams and one QB slot | 126 | 146 | +20 (6), 7 of 7 |
  | The same with 16 teams and SUPER_FLEX | 167 | 191 | +24 (6), 7 of 7 |

- Checked from 2009 on, which leaves the first fits little to go by, every gain is still there and
  smaller: +0.151 (0.022) in the rank correlation, +87 (42) and +138 (37) points for the first 60
  and 120 names, and +5 (8), +13 (5) and +18 (5) points a pick for the three startups, so with 8
  teams it is not clear of its margin.
- How far out it was, in points a game: 4.0 on average for those said to score 12 or more, 3.5
  for 8 to 12, 2.8 for 4 to 8, 4.2 for rookies taken in the first 12 picks and 2.9 for those taken
  from the 13th to the 64th, who scored 5.9 where it said 5.1. Players on no depth chart scored
  0.8 where it said 2.1: their fit is made on everyone, listed or not.
- In a redraft league both the veterans and the rookies have a part in the gain, as the table
  shows. In a dynasty league's yearly draft the order of the rookies came out about level with the
  order of the NFL draft. What the forecast adds there is one scale for rookies and veterans.
- What a player adds in each of the next five seasons has a fit of its own, on his forecast, his
  age, whether he is a rookie and how many players at his position the league starts. Five is as
  far as it was checked. It leans high. For the players it put highest in the drafts of 2014 to
  2020, as many as five rounds pick, the points it said they would add and those they did were:

  | League | Quarterbacks | Running backs | Receivers | Tight ends |
  | --- | --- | --- | --- | --- |
  | 8 teams, two QB slots | 106, did 71 | 123, did 109 | 103, did 89 | 79, did 68 |
  | 12 teams, one QB slot | 90, did 66 | 131, did 110 | 126, did 108 | 89, did 83 |
  | 16 teams, SUPER_FLEX | 186, did 135 | 176, did 158 | 155, did 148 | 123, did 88 |

- Of the rookies taken in the first 12 picks of those drafts, the nine receivers were said to add
  160 points in the 12-team league and added 94, 180 with 16 teams and added 113, and 77 with 8
  teams and added 39. The 17 quarterbacks were said to add 39 with 12 teams and added 89, and the
  5 running backs 204 and 350. A slope of their own for rookies brought the receivers from 141
  said to 116, over leagues starting 24, 42 and 47 of them, against 83 done. It is not used: the
  startups came out level with it (0.4 and 0.6 points a pick better and 1.3 worse), and the tight
  ends worse on the drafts from 2009 on. That was tried in scratch code that is not kept.
- The later seasons were fitted on leagues that start up to 32 quarterbacks, 48 running backs, 60
  receivers and 24 tight ends, and the rows go on past that. Set against holding them at those
  sizes, on drafts the fit did not see, going on came nearer for 40 quarterbacks and a little less
  near at the other three positions, and the points a pick of a startup came out about level. The
  board says not to rely on them there.
- A square root of the NFL pick made the first few picks too good: a running back taken third was
  forecast at 18.2 points a game, where those taken in the first five have averaged 12. With 32
  added to the pick first he is at 14.5, and the later rounds were forecast better on seasons the
  fit did not see.
- Tried, and no better: a player's college statistics, his age when drafted, his tests at the
  combine, the other players at his position on his team, and the depth chart at receiver.
- Sleeper lists a player who is ruled out at the back of his team's depth chart. On its list of
  2026-12-26, of the 106 quarterbacks, running backs and tight ends who were out, on injured
  reserve or on the list of the physically unable, none was listed first and 85 were behind every
  fit player. It leaves the questionable where they were: 6 of 10 were listed first.
- So a player who is ruled out is forecast as if he were fit: moved up the chart past those he is
  forecast to outscore, as far as the first he is not. In the last 21 days before the season he
  then keeps a share of that for this season
  ([#345](https://github.com/JustinGOrefice/SportsTools/issues/345)): 54% when he is out,
  doubtful or suspended, and 29% on a reserve list. The shares are what the players said to score
  4 or more a game as if fit, at all four positions, went on to score of it. Those on reserve are
  from the opening weeks of 2021 to 2025, and the others from those of 2010 to 2025:

  | Hurt as the season opened | Players | Said, as if fit | Did | Share (90% interval) | Said 4 to 6 | 6 to 8 | 8 or more |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | On reserve | 50 | 7.3 | 2.1 | 29% (21% to 37%) | 34% | 24% | 27% |
  | Out, doubtful or suspended | 103 | 7.6 | 4.1 | 54% (45% to 62%) | 55% | 63% | 48% |

  The fit players said to score as much did 99% of it. Counting every hurt player, whatever he was
  said, the shares are 21% and 60%. The 25 suspended did 47% on their own. From 2021 the rosters
  list them as on reserve, with a code of their own, R40.
- Those on reserve kept 12% in 2016 to 2020 (31 players), and 23% over all ten seasons, which the
  board went by first. The owner chose the later five on 2026-12-27. What `Later` goes by for them,
  below, still comes from 2016 to 2020, the only ones with five seasons after them.
- Until #345 a hurt player at the other three positions lost points only by his place at the back
  of the chart, and a receiver lost none, as the chart is not used for them. How far each way
  missed what these players did, in points a game, with the shares taken from the other seasons and
  the players on reserve counted from 2016 on:

  | Said 4 or more as if fit | Players | Did | Shares: said, missed by | The chart: said, missed by |
  | --- | --- | --- | --- | --- |
  | Receivers on reserve | 35 | 1.8 | 1.8, 1.9 | 6.3, 4.6 |
  | Receivers out, doubtful or suspended | 56 | 4.0 | 3.5, 2.8 | 6.6, 3.8 |
  | The others on reserve | 46 | 1.5 | 2.2, 2.1 | 3.4, 3.0 |
  | The others out, doubtful or suspended | 47 | 4.2 | 4.7, 3.2 | 3.7, 2.9 |

  The chart was nearer in the last row only for its 11 quarterbacks, who did 3.3: the shares say 7.0
  and the chart 2.1. For the 36 running backs and tight ends the two missed by 2.6 alike. The
  quarterbacks are too few to go by apart.
- In a 12-team league the shares added 31 points more than the chart alone to the first 60 names
  (standard error 12) and 20 more to the first 120 (8). Used for receivers alone they added 33 (13)
  and 14 (8) more. Startups drafted level: from 0.2 points a pick worse to 0.3 better (standard
  errors 0.4 to 0.9).
- His team-mates go by the chart as it stands. The 202 whom that moves up were said 3.6 points a
  game and did 3.5. With the hurt player moved up they were said 2.1, and missed by about as much.
  Drafted that way the first 60 names added 20 points more (standard error 21) and the first 120
  added 14 fewer (8), so neither way is clearly better.
- `Later` counts a hurt player as if he were fit, but for the lesser ones on a reserve list in the
  same 21 days. Over the five seasons after, set against what `Later` said in a 12-team league:

  | As the season opened, 2010 to 2020 | Players | Said | Did | Added anything |
  | --- | --- | --- | --- | --- |
  | Out, doubtful or suspended, said 4 or more a game as if fit | 79 | 55 | 35 | 21 |
  | On reserve (2016 on), said under 6 | 335 | 6 | 0.4 | 3 |
  | On reserve, said 6 to 8 | 6 | 49 | 1 | 1 |
  | On reserve, said 8 or more | 7 | 57 | 49 | 3 |

  Fit players said 4 or more did 76% of what it said and those in the first row 64%, which is not
  far enough apart to take more off: a share for them drafted startups 0.2 to 1.2 points a pick
  worse (standard errors 0.6 to 0.9). On reserve it counts nothing under 6 points a game at half a
  point a catch, all from 10 on and a part between. That missed the 348 by 1.7 points and not by
  7.7, and drafted the startups the same. Where it begins and ends rests on the 13 said 6 or more,
  and is a judgement: the three who added anything of the seven were said between 8.5 and 9.8, and
  the two said 10 or more added nothing.
- An injury counts from 21 days before the season's first game, which leaves out most of training
  camp. The figures are for tags as the season opened, and one in the middle of August may mean
  less. A tag can also be left from the season before. The 223 who had ended the season before on
  reserve, and were said to score 4 or more as if fit, did 6.7 points a game in 2017 to 2025, where
  that said 7.9. So before the 21 days everyone counts as fit.
- The 21 days, the 6 and the 10 points, and counting a suspended player as one who is out are
  Claude's choices. Hurt kickers and individual defenders are not marked down, and were not
  measured.
- Moved up, a player does not always get his own place back. One his team lists first though a
  team-mate is forecast to score more goes behind that one, as Sleeper's list no longer says that
  he was first. On the opening weeks of 2014 to 2025 the first player listed was forecast below a
  team-mate on 188 of 1,140 charts. The other way round, one listed behind a team-mate he is
  forecast to outscore counts as ahead of him once he is ruled out, so 54% of that can be more than
  he was forecast while fit, above all for a quarterback.
- Other ways of moving him up were tried. Moving a hurt player to just before the first he would
  outscore took him past better players listed behind that one, and cut the forecast of a top rookie
  on Sleeper's list by a third. Giving him the lower of his forecasts with and without a place could
  put a third-string player above a better one who was hurt. All of these checks were made in
  scratch code that is not kept.
- Sleeper goes on naming an NFL team for some players years after they stopped playing. One who
  came into the NFL three or more seasons ago, has not played in the last three and is on no depth
  chart is left off the board. On 2026-12-27 the list still gave a team to 46 who came and had not
  played so, 5 of them on a chart.
- Fullbacks are left out of the fit. The rosters call them running backs from 2016 and Sleeper does
  not, so on the charts the fit read they took places among the running backs that they never have
  on the board.
- A league's scoring goes in by what it would have paid each player for his last three seasons,
  against half a point a catch, held towards what it paid his position by 50 points. That,
  listing kickers and defences past the ones a league starts after everyone else, listing players
  who add less than 5 points in all by this season's points over the replacement player (without
  which a dynasty league's defenders just short of a starting place came after hundreds of
  others), and setting kickers and defences against the last of them where a league starts every
  one there is, are Claude's choices and were not checked on past seasons.
- A kicker goes by his projection as it is. Until 2026-12-27 the board kept a quarter of his
  difference from the average kicker, another choice of Claude's. Set against what kickers went on
  to score a game, in 2013 to 2026, 0.28 ± 0.13 of the difference lasted to the next season, so a
  quarter was about right. With the harder pull of
  [#349](https://github.com/JustinGOrefice/SportsTools/issues/349) in the projections (Phase 7,
  Kickers) 0.96 ± 0.44 of what is left lasts, so the quarter was taken out, as the owner chose
  that day. The best kicker's edge over the 13th is 11.4 points a season, where it was 10.2 and
  would have been 2.8 with both. The share is loosely measured: on 2020 to 2026 alone it is
  0.56 ± 0.50. Margins count each season as one unit.
- The NFL picks come from DynastyProcess's id table and nflverse's rosters.

Since 2027-01-02 the board keeps the forecast after the first kickoff for a player with no game to go
by, as the owner chose that day
([#612](https://github.com/JustinGOrefice/SportsTools/issues/612)). The values that take its place
then rest on games, so in a league that drafts on the first weekend every rookie and everyone who
had missed the season before dropped off the board at Thursday's kickoff. In a made-up league of two
teams a running back taken first in the NFL draft was the best player there an hour before it, and
on Friday was one of "2 rookies who have yet to play".

- It is for quarterbacks, running backs, receivers and tight ends who have an NFL team and no game
  in the statistics of this season or last (`preseason.unplayed`). It holds until the statistics
  have a game of the player's NFL team in this season. From then on he has a value once he has
  played, and until he does he is counted under the board and not ranked, a veteran as well as a
  rookie. So on Friday it still holds for 30 of the 32 teams, and after week 1 for none but one
  whose first game was put off. A rookie who is hurt in week 1, and does not play in it, drops off
  then too.
- The values count a player's points a game in every game he is not ruled out of, and the forecast
  is in points a team game. So it is divided by the availability of `values/curves.py`, the share of
  their team's games that players of his position and age play, 77% to 86%. No figure was measured
  anew. A made-up receiver who scores 16 a game in 14 of the 17 games of each of three seasons is
  forecast 12.9, which comes to 15.2, where the values have him at about 16. The running back above
  is forecast 14.4 and counts 17.2 in each of 16 weeks: 275.1 points, second on Friday's board.
- From there such a player is valued as everyone else is (`Projector.at_rates`): his team's bye,
  this week once his game has kicked off, the weeks he misses when ruled out or on injured reserve,
  the chance to still be in a league that cuts a team each week, and in a dynasty league the later
  seasons by the age curves. One who is ruled out goes by the forecast as if he were fit, and not by
  the 54% or 29% of it, since the values take off the weeks he misses.
- Nobody else's figures change. The replacement level is found without these players
  (`league_values`, `apart`), and the chance to still be in a league that cuts a team each week
  goes by the projections, which they do not have. On 120 made-up leagues around the first weekend
  `values`, `waivers`, `trade` and `start-sit` printed the same as before, and so did the board but
  for these players, and for what others add to a team that has taken one.
- What it cannot say. The level is a little low in a league that would start some of them. The
  availability was measured on players who had played the season before, so if rookies, or players
  back from a season out, miss more games than they do, their points are a little low. On the first
  weekend the others' projections go by last season's games. The forecast goes by the two seasons
  before it as well, and by what rookies score, which holds back a player with one great season, so
  a rookie can stand a little lower on Friday than an hour before the season. None of this was
  checked on past drafts.
- The forecast reads the last three seasons' statistics and the table of NFL picks, as before a
  season, and only while there is such a player. They are kept for six hours, and a draft being
  followed since before the kickoff has them already. If they cannot be read the board is not shown,
  and the error says why, as before a season.

## Suggested order against the calendar

The first plan expected Phases 0 to 2 to be a tight target for this season, and left the
web app and the model to the offseason. A first version of every numbered phase was built
on 2026-12-10 and 2026-12-11, so the order now is mostly about running and checking what
is built:

- **Now to early January 2027.** The fantasy regular season is ending, and most leagues
  play their playoffs in Weeks 15 to 17. The weekly commands exist in time for them.
  `start-sit`, `waivers`, `alerts`, `matchups`, `playoffs` and `exposure` were run against
  the owner's leagues on 2026-12-11, and so was the web app, in Chrome on a computer and
  installed on an Android phone. Since 2026-12-12 the chance to win a matchup covers a
  playoff round of two weeks as a whole. What still helps this season is a look at the
  start/sit page and a league's own page on a phone, which Phases 2 and 4 list, and a
  first run against the owner's leagues of what has been tried only on made-up leagues
  since, such as the round's score so far in a two-week round
  ([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)) and the Trade and Values
  tabs.
- **January and February 2027.** The NFL playoffs and the Super Bowl are a busy period for
  sportsbook promotions. The key for The Odds API exists. `promos` has been run against
  real prices with the example promotions and with the owner's own, as have `smart-bets`
  and the bet log, where a first bet was logged and settled on 2026-12-11. This is the time
  for a first closing price on a moneyline, a spread or a total, which Phase 6 still lists
  and the server's watch reads near each kickoff since 2026-12-21, and to log enough bonus
  bets to replace the 70% assumption
  ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)), each on its game so it
  gets a closing price: `bets report` measures them since 2026-12-21, and Log this bet on the
  Promotions page, merged on 2026-12-23 and on the server since 2026-12-26, puts a
  recommended one on its game. The 70% is replaced once at least 20 settled ones have a worth
  at the close, with a margin of 5 points or less at one standard error, as the owner chose on
  2026-12-26 and 2026-12-28. What was merged on 2026-12-23 for the end of the
  season ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) went to the server
  on 2026-12-26 (Phase 4). Week 18 is the weekend of 2027-01-09 and 2027-01-10: nflverse's
  schedule, as fetched on 2026-12-21, gives all 16 of its games the same time, 1 PM on the
  10th, so their days and times are not known yet. Sleeper should leave week 18 about
  2027-01-12. Its public state is to be looked at then, and again in the offseason, to record
  what week it gives, when its leagues move on to 2027 and whether a renewed dynasty league has
  its rosters at once, which its values and trades take as given. From then the rookie
  picks' figures, like the age curves, the kickers' spread and the draft board's forecast, can be
  fitted again with the 2026 season
  ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)).
- **March to July 2027.** The offseason work. Week 1 of 2027
  ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) has been tried only on a
  made-up schedule, so it is to be tried again once the NFL's is out. Its betting lines, which
  the owner chose on 2026-12-21, are shelved: on 2026-12-24 the owner chose no paid plan of
  The Odds API, and the free plan cannot give the data they need to work ("Decisions"). The
  other open items in the table below fit here too.
- **August 2027.** The drafts, the first with the draft assistant, and the yearly re-read
  ("Legal and compliance").
- **September 2027.** The first full season on the complete tool.

### Open issues

Each open issue, with what has merged, what is left and what is parked or waits for the
owner, checked on 2026-12-31. "What's next" at the top has the short list. Merged is not
deployed: Phase 4 records what went to the server.

Closed since the table was last refreshed on 2026-12-25: #388 (#389), the weekly digest's
short notification, #402 (#408), a sport on the Smart bets page and logging from it, #404 (#406),
what the app says when it cannot reach the service, #405 (#407), updates to the server's container
images, #412 (#414), what the app says when a form's answer was lost, #415 (#421), `smart-bets` and
a bet already in the log, and #417 (#424), money on a game counted twice, all filed on 2026-12-31,
and before them #76 (#323), #270 (#277), #290
(#303 to #307), #291 (#297), #292 (#299), #294 (#302), #295 (#301), #296 (#298), #308
(#311), #309 (#310), #312 (#313), #314 (#315), #318 (#322), #319 (#324), #320 (#321), #326
(#330) and #333 (#334), the last five filed and closed on 2026-12-26, #332 (#343) and #331 (#344),
filed that day, #345 (#346) and #349 (#354), filed on 2026-12-27, and #223 (#355), SGP+ and SGPx, and
#370 (#459), whether to go on with nflverse's snap counts,
#361 (#372), #362 (#374), #363 (#373), #364 (#375), #368 (#380, #383), the push in the promotions
and how often an alternate spread is one, #369 (#381) and #367 (#387), the open reserve spot
before a drop, #366 (#409), the playoff weeks that count for a team, and #365 (#419), players on
injured reserve in the moves and trades, all filed on 2026-12-28,
#377 (#379), the first publish of the wiki, and #396 (#398), the digest's line for a finished
league, #410 (#416), a one-week injury tag's room on a playoff bye, #390 (#420), a team still
in told it is out of the title race, and #423 (#452), a bye in the playoff bracket that Sleeper
does not give, the last four filed on 2026-12-31, and #440 (#453), an earlier game with no score
that turned off this week's injury statuses, #436 (#460), a player listed Out or Doubtful
counted as out of every later week's lineups, and #427 (#428), a fit, Out or Doubtful player on
the reserve list, the last three filed on 2027-01-01.
Filed and closed on 2027-01-01 too: #467 (#469), the pins of uv's and rclone's images; #463
(#511), a bet logged twice when its form was sent twice; #464 (#492), a stake of exactly what the
bankroll rules leave; #465 (#513), a quote mark left open in the bet log; #466 (#508), what the
app says of a bet logged once its form is gone; #468 (#514), open bets on a game where there are
no bankroll rules; #491 (#510), what the server's containers may do; #486, #490 and #504 (#512),
the versions of what CI and the hooks fetch, and Dependabot's auto-merge; #443 (#534), an old
backup that cannot be deleted; #441 (#535), a note or a reason too long for the bet log; #470
(#536), a starter with no NFL team; #445 (#538), a player two books spell differently; #474 (#537),
a game gone from the odds provider that stopped the promotions; #431 (#539), a hedge on a moneyline
where a draw is priced; #540 (#547), a bet logged as its form left the page with no word of it; #543
(#548), a boosted price whose game is in play; #541 (#551), a starter let go by his NFL team after
his game; #544 (#549), an accent in a player's name on the exposure page; #545 (#553), a player two
books spell differently left out of `check-estimate`; #546 (#552), a bet on a son taken for one on
his father; #542 (#550), a starter to be taken out once every game has kicked off.
Filed and closed on 2027-01-02: #559 (#562), a parlay that refused a son's leg beside the same leg
on his father; #555 (#563), ø, ł and đ that never matched o, l and d; #557 (#564), a bench player on
a bye to be checked before kickoff; #556 (#565), an opponent who may still change his lineup after
the last kickoff; #560 (#566), a book that lists one player under two spellings; #554 (#567), a bet
on a son tied to his father on the exposure page; #558 (#568), a starter let go after his game whose
slot `waivers` and `trade` took as open; #561 (#569), a starter who has played and is signed by a
team that plays later in the week; #575 (#577), two wrong words for a player with no NFL team, in
`matchups` and `alerts`; #574 (#578), an error in place of `waivers`, `values` and `trade` when
Sleeper leaves out the matchups in a league that cuts a team each week; #572 (#579), a book with two
prices on one side of a line, counted twice for it and never for the other side; #573 (#580), a
father and a son in one game who were not told apart in same-game parlays; #570 (#581), a trade that
found nobody for a player typed without his accents or stops; #571 (#582), a team typed without its
accent that no bet or promotion found; #576 (#583), this week counted in the values of a player who
had already played in it; #585 (#592), `--league`, which needed the league name's accents; #584
(#593), a rookie pick whose first team had to be typed with its accents; #586 (#594), a team whose
whole name is part of another's, and "St" found inside "West"; #587 (#595), your own book's price
for a side it has at two prices, which was still bet, hedged and kept as a close; #588 (#596), a
player who is ruled out, whose missed weeks still cost him a replacement player's points; #589
(#597), the values of a draft being followed, which stayed as they were before a kickoff; #590
(#598), the weekly digest, which one league's missing matchups ended for every league.
Two closed on 2026-12-26 with no pull request: #7, since what was left of it went to #83, #188,
#190 and #223, and #77, as not planned. The rows below name them where they moved an open issue on.
The fixes to the reviews (#298, #311, #313, #315) come under no open issue, since the performance
review's issue, #33, is closed.

| Issue | Merged | Left | Parked, or waiting for the owner |
|-------|--------|------|-----------------------------------|
| [#1](https://github.com/JustinGOrefice/SportsTools/issues/1) | Each player's value over a replacement player to the league's last playoff week, from its scoring, starting slots, size and injuries, with later seasons in dynasty leagues, which the waiver wire and the trade analyzer use (#108, #113, #115, #179, #180); what a rookie pick is worth, measured on past drafts, and the check of later values from the rate the tool really uses (#234); a dynasty league's values and trades between seasons, with a player who has no NFL team kept and marked as unsigned (#238); a dynasty league's rookie picks in its values and in the trade analyzer (#243); worth today, and draft day against today, in the draft and trade reviews, with players already rostered left out of a carried-over draft's places (#253, #257); the next rookie draft's picks counted where the standings say they are likely to fall, until its order is set (#273); a rookie taken in a rookie draft who has yet to play counting his pick's worth (#275); snap counts taken from 2013 and the 2002-2007 supplemental picks left out of the rookie fit (#279); a pick found in a trade by the name it is listed under (#284); in a guillotine league, each later week weighted by the chance the team is still in the league then, in the values and the trade analyzer (#306); a player on injured reserve counted in the values and the trade analyzer from the week he may return, at the chance that he is back by each week, as the waiver wire counts him (#321); team defences projected and valued, this season only (#335); individual defenders projected and valued, with age curves of their own (#337); a spread around the rate a player is expected to score at in each later season, with rookie picks on the same scale and a stash margin of 60 points in place of 17 (#352); a small spread of the kickers' own (#357) | Nothing to build. The yearly fit with the 2026 season, after week 18, about 2027-01-12 | Nothing now. Tackles on kicks and punts stay in the tackles of team defences and individual defenders, and a week whose snap counts are not out counts the defenders with statistics, as the owner chose on 2026-12-26. Keeper leagues count this season alone, as the owner chose on 2026-12-17, and later values keep starting from the usage model's rate, as the owner chose on 2026-12-23 |
| [#6](https://github.com/JustinGOrefice/SportsTools/issues/6) | The service, the installable app, its screens, the login, CI and hosting (#29, #35, #84, #146, #181), with the tests on Windows a required check (#225); adding, settling and closing bets, matching them, and the promotions form (#150, #155, #164, #166, #167, #168); removing a bet logged by mistake, which the command line asks about first, removing it only on `y` or `yes` then Enter, or with `--yes`, changing a settled bet's result, correcting a bet's details, matching it to its game and naming its player, each keeping the earlier row in the log's history (#213, #217, #218, #221, #228, #229); logging a bet the promotions recommend, or its hedge, from the Promotions page (#239); the pre-kickoff alert (#196, #208), whose alerts with no game last until the week's last kickoff, are kept as sent across restarts and reach a device turned on mid-week, and which sends a notification again to any device whose push service could not take it (#214, #215, #224); the weekly digest (#201), which follows the same rules for each device (#224); and the player list's daily fetch (#209); a device sent nothing while its push service asks it to wait, by the watches, `digest --send` and Send a test alike (#281); a main spread's or total's line corrected keeping its closing price, and `bets player` asking the reason on a settled bet (#283); Send a test and `digest --send` held back no longer than a push service's wait, since the watches keep the wait's end and not their next try (#301); the Matchup and Playoffs tabs' chances for a guillotine league (#304, #305) | A league's own page on a phone, and an iPhone | A look by the owner at both. A job that refreshes the projections is not needed, as the owner chose on 2026-12-26, since commands rebuild them once nflverse's data is 6 hours old. The owner settled two more on 2026-12-22: the bet log and the promotions stay in their files, which meets the SQLite box as worded, and no setting is changed in the app |
| [#10](https://github.com/JustinGOrefice/SportsTools/issues/10) | Lineup alerts (#40, #60), the chance to win a matchup and the playoff odds (#56, #57, #61, #62, #63, #64, #67, #87), the exposure view (#58, #59) and the trade analyzer (#147, #177), which counts injury cover since #263 and no longer hangs on a team that lists a player twice, which no Sleeper roster does (#310); in a guillotine league, told by Sleeper's league type, the weeks it has left and the chance to survive the week's cut and to be the last team left, in place of the matchup and playoff odds, best ball included (#303, #304, #305, #307); the draft assistant's command (#334) and its page in the web app (#343), and the forecast its board ranks rookies and veterans by before a season (#331) | Where others draft players, on the draft board, if a provider permits it; the daily fantasy optimizer; Yahoo leagues through its documented API, as ESPN's is undocumented | Prop lines as projection input need a paid plan of The Odds API, since checking them needs past props, which only paid plans have ("Decisions", 2026-12-24). The daily fantasy optimizer waits for the owner to accept the reading of the rules on #11, and Yahoo leagues for the owner's word on its terms, read in a comment on #10, both on 2026-12-26. The weekly brief is not needed, as the owner chose that day, since the weekly digest (#201) covers it |
| [#11](https://github.com/JustinGOrefice/SportsTools/issues/11) | Sleeper's, The Odds API's and the books' Pennsylvania terms, the projection licences, the notice, the login, the tax rules and the log's fields (#12, #15, #17, #22, #44, #146, #181); the official text of 58 Pa. Code §§ 1401a.7 and 1408a.4 ("Pennsylvania's sports wagering regulations") | Pennsylvania's fantasy contest rules and the sites' rules on CSV files, before the daily fantasy optimizer: read on 2026-12-26 in a comment on the issue, all but DraftKings' help page on CSV files; the yearly re-read before each season | Sleeper's written answer on its documented API, which the owner is to ask for ("Read again on 2026-12-27"). Whether the owner accepts the reading of the fantasy contest rules, and whether a lineup this tool suggests counts as a third-party tool under DraftKings' terms, which its text does not answer. The yearly re-read is tracked in "The yearly re-read" under "Legal and compliance", as the owner chose on 2026-12-26 |
| [#75](https://github.com/JustinGOrefice/SportsTools/issues/75) | A season with no statistics yet, which loads from the season before, with a test of each weekly command, the reviews, the pages and the alert and digest watches in week 1 (#231); the end of the season, where each of them says that it is over and points to its review, and looks at week 1 of the next one once its schedule is out (#232); opening night, where last season's games stand in until the new season has statistics, with a note in each report saying so (#237); a dynasty league's values and trades between seasons (#238); waivers in week 18, which suggest only stashes for later seasons, and those only in a dynasty league, once a league's playoffs are over (#241), which once a dynasty league's championship is over follow Sleeper's rules for the offseason instead, with stashes listed in the renewed league once it allows moves (#285); the moved teams' old names mapped, and a spread setting for a full point a catch (#280); week 18 counted in no league whose settings do not put its playoffs in it, a league without playoffs taking week 17 as its last, and no week after a league's last graded in the reviews (#289); a league Sleeper lists as complete early read as over in every command and tab (#297); the check before a renewed league's draft run in keeper leagues as well as dynasty ones (#299); the full-point spread setting tested on seasons it was not fitted on, where no setting did better than 0.99 by more than the margin, and kept at 1.03 as the owner chose on 2026-12-25 ([#294](https://github.com/JustinGOrefice/SportsTools/issues/294)); the week-1 lean of players on a new team, tight ends and running backs, measured as the owner chose on 2026-12-23, where no group's multiple did better on 2020 to 2026 by more than its margin, so week 1's projections are unchanged (#322); a script kept in the repository that fits the usage model's settings again, on 2013 to 2019, and tests them on 2020 on, changing no setting itself (#324); a finished week graded only once every game's statistics are in, or 3 days after a game's kickoff without it, naming the game (#342) | A try on the 2027 schedule and its game lines, and `scripts/week_one_spread.py` again once its regular season is played: how far week 1's projections miss was measured on 2026-12-24 (#247), and its confidence figures need no change; running that script, which Claude suggests doing once the 2026 regular season is over, after week 18, and changing a setting only if it does better on the seasons it was not fitted on, as the owner chose on 2026-12-24, which Claude reads as by more than its margin; Claude suggests a change goes in a pull request of its own, with the spread settings fitted again on the changed model (Phase 7, "Fitting the usage model's settings again") | Box 2, what week 1 rests on: the owner chose betting lines on 2026-12-21 and said yes to a plan for them on 2026-12-23, then chose no paid plan of The Odds API on 2026-12-24. The free plan cannot give the data they need to work, so they are shelved and none of them is merged. Week 1 rests on last season's games, with a note ("Decisions"). |
| [#83](https://github.com/JustinGOrefice/SportsTools/issues/83) | The one-sided prop estimate measured again and held to 20 points from the main line (#109, #112); what the logged bonus bets returned and were worth at the close, with counts and margins (#206), and each one's own closing line in the same terms (#233); odds past -100,000 or +100,000 refused as a typo where a bet is entered, a bet at absurd odds read in every view, and no bet past those odds recommended, a boosted price included (#282, #288); a bet on a player's alternate line, a bonus bet among them, given a fair chance at the close, so that it has a worth there (#372) | Putting the measured worth in place of the 70%, once enough bonus bets are logged | Nothing to decide. It waits for at least 20 settled bonus bets that have a worth at the close, with a margin of 5 points or less at one standard error, as the owner chose on 2026-12-26 and 2026-12-28 |
| [#188](https://github.com/JustinGOrefice/SportsTools/issues/188) | A boost for a sport other than the NFL says why no same-game parlay is listed (#204); the sources the owner accepted for college sides and totals, and SportsDataverse's box scores (#207); same-game parlays of college basketball and college football games, two or three legs from a game's moneyline, spread and total, measured on those sources, listing only the sides with the total that a band's lean makes likelier (#219); same-game parlays of NBA games, measured for want of past lines with the free data already approved, a weaker method the owner said yes to, on Bet Better's win chances with a spread worked out from them and a typical total, which were Claude's choices in building it, and what a boost on 3 legs of one game is worth (#236); an NBA spread listed only with the total it leans to (#245); college football's favourite winning by less than the points, counted at 0.83 of its chance up to 14 points and whole past them, and college basketball's moneyline with the total where the favourite gives 10 to 15 points, at the link of -0.070 for winning (#246) | Nothing to build now. SGP+ and SGPx moved to their own issue, #223, as the owner chose on 2026-12-22, and were built there on 2026-12-28 | NBA player props need past lines, or a measurement of their own, and paid data is parked by the owner. Measuring the NBA's links, and the college links as the owner said yes to on 2026-12-22, again on closing lines waits for a documented source of them to be allowed: the one found is paid. College player props are not offered in Pennsylvania, so none are planned ("Pennsylvania and college player props") |
| [#189](https://github.com/JustinGOrefice/SportsTools/issues/189) | The data sources recorded: SportsDataverse's play-by-play and Bet Better's pre-game win chance, NBA 2021-22 to mid-March 2026 (#207); Early Win on NBA moneylines, `kind = "early_win"` with a lead of 5 to 20 points, valued from the measured chance of leading by it and still losing, with its hedge, its report lines and the Promotions form (#216) | Nothing to build now. Other sports were not measured, so none is valued, and a lead under 5 or over 20 points is refused | Paid play-by-play, parked by the owner. Should Early Win be measured again once SportsDataverse's rollback copy of the NBA play-by-play is gone, what replaces it is the owner's to pick |
| [#190](https://github.com/JustinGOrefice/SportsTools/issues/190) | King of the Court as a kind of promotion, `king_of_the_court`: each player's chance of leading the night from the books' points, rebounds and assists lines, the share he is likely to pay, the cheapest bet that qualifies, its report lines and the Promotions form (#399), and a read of a real night's prices with DraftKings' own lines up, on 2027-01-01 | How many people enter, worked out again as more nights' shares are known | The terms past the eighth, which the owner's copy stops at |
| [#293](https://github.com/JustinGOrefice/SportsTools/issues/293) | Before a renewed league's draft has a date, its moves are listed, with a line that the draft has no date set yet: stashes in a dynasty league between seasons, pickups from week 1 otherwise (#300). This rests on Sleeper's help pages alone, so the owner reopened the issue on 2026-12-25 for the check #300 did not make | What Sleeper's drafts call gives for a draft before it has a date, and the comment on `start_time` once that is known. The cache holds one drafts answer, for a complete draft with a start time, so it does not show this | Both checks need the owner's account at the next renewal: the renewed league's drafts answer and transactions before a date is set, and whether the Sleeper app offers an add then. If adds stay closed until a date is set, `_draft_wait` is to close them again, as before #300, which is Claude's suggestion |
| [#336](https://github.com/JustinGOrefice/SportsTools/issues/336) | The links between two players in one game, ruled out as the cause (#330); the reasons found, with `scripts/matchup_lean.py`: receivers projected high run too high, and starters miss further than their spreads say, which the start/sit calls hide (#348; "Other features", item 2); what putting them right needs, built and not in use: a usage decay for each position, three other shapes of spread, and the scripts that try them, with a trial run (#356) | Putting both right with the usage model's fit after week 18, as the owner chose on 2026-12-27 (Phase 7, "Fitting the usage model's settings again") | Nothing until the figures of that fit are in, when changing a setting is the owner's decision |
| [#392](https://github.com/JustinGOrefice/SportsTools/issues/392) | A player whose game has started named as the drop for a pickup who has played himself, the move said to be a claim for the league's clear day and counted from next week on (#422) | Nothing | Whether a player whose game has started can be the drop for a pickup yet to play where the league's `bench_lock` is off, which the issue leaves to settle first and which is not built: that rule is kept as it was |
| [#403](https://github.com/JustinGOrefice/SportsTools/issues/403) | The measurement on held-out seasons, in both sizes of league, with where the gap comes from, what each correction would do and how much of the draft board's miss the other way is its count, with `scripts/quarterback_later.py` (#413; "Player values"). No value in use changed | The steps by the games played, tried with the fit after week 18, about 2027-01-12, and taken only if they bring the league with two quarterback slots closer and miss by more, beyond chance, in neither size of league | Nothing until that fit: the owner chose on 2026-12-31 to change no value before it |
| [#425](https://github.com/JustinGOrefice/SportsTools/issues/425) | Nothing yet | For a dynasty team with no week left that counts, a player who has played named as the drop for a stash who has played, as #392 does in `targets.py`; `stashes.py` never names one | Whether to build it, as it was filed on 2026-12-31 and not picked up |
| [#519](https://github.com/JustinGOrefice/SportsTools/issues/519) | The research on Pennsylvania's other online books; one list of the owner's books (#521); BetMGM, for its prices and its promotions, with no hedge (#522); Fanatics in the bet log, where no prices are read (#525); the check of a price typed in by the owner, as a command (#530) and as a page (#531) | Three of the ten books read for a fair chance, which the free plan probably leaves out | Which books come after Fanatics, and which take the three places |

## Other features worth building

These are tracked together in
[#10](https://github.com/JustinGOrefice/SportsTools/issues/10) until each is picked up. In
rough order of value for the effort:

1. **Lineup alerts.** A starter ruled out before kickoff, a player on bye or an empty slot.
   Built on 2026-12-11 in `src/sportstools/lineup/alerts.py`, with `sportstools alerts`
   to show it:
   - Each lineup is checked as it is set now, without projections: an empty slot, a
     starter on a bye or without an NFL team, a starter the lineup engine counts as ruled
     out, and a questionable starter as a warning. A starter whose game has kicked off is
     locked and is not checked, and neither is anything once the week's last game has
     kicked off.
   - Each alert names the bench players who could take the slot. Which to start is left
     to `start-sit`.
   - A best-ball league is skipped, and so is a team Sleeper lists no game for in the
     league's playoffs, by the reading of the matchups the performance review uses. Since
     2026-12-21 a round Sleeper has not paired yet is checked, every league is skipped once
     its last playoff week is over, and the start/sit calls skip both cases in the same
     words, as Phase 2 records.
   - The injury statuses are as old as Sleeper's player list, which Sleeper asks to be
     fetched at most once a day. The client now says when it fetched the list, and the
     report shows it.

   A notification sent to a phone before each round of kickoffs, from `alerts --watch`,
   followed on 2026-12-21, as Phase 4 records
   ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)). An injury report
   fresher than Sleeper's daily list was looked for on 2026-12-18
   ([#79](https://github.com/JustinGOrefice/SportsTools/issues/79)): no free documented
   source was found to have one in time, so the alerts keep the daily list.

   The web app gained an Alerts page the same day, and a count of each league's alerts on
   its leagues page, which Phase 4 records.

   It was run against the owner's leagues on 2026-12-11. It flagged each questionable
   starter with the bench players who fit his slot and could still play, left out a
   bench player on injured reserve and one whose game had been played, skipped the team
   that is out of its league, and said that the injury statuses were most of a day old.
   No result of that run is recorded here.
2. **Matchup win probability and playoff odds.** Simulating the week and the rest of the season
   also shows when to prefer a safe player over a volatile one. The week's chance to win
   was built on 2026-12-11 in `src/sportstools/lineup/matchup.py`, with
   `sportstools matchups` to show it:

   - Each starter's score is treated as the start/sit calls treat it: normal around his
     projection, with its spread, and linked to a player in the same game on either team
     by `SAME_GAME_LINK`. A team's score is the sum of its starters', so the gap between
     the two is normal and the chance to win is the chance it is above zero. Under these
     assumptions the figure is exact, so nothing is simulated.
   - The chance is given for the lineup as set and, when `start-sit` would change it, for
     the recommended lineup. The opponent's lineup counts as Sleeper has it set for the
     week, and a slot of theirs that will not score as it stands is pointed out until every
     game of the week has kicked off (#556).
   - A starter whose game is over counts at his points in Sleeper. One whose game is on
     counts at his points so far and the share of his projection for the time left on the
     clock, taking a game to last three and a half hours and to score at an even rate,
     with the variance cut by the same share. That is rough, and the report says so.
   - A starter on a bye, without a team, ruled out or without a projection counts as 0.
     Team defences and individual defenders had no projection until 2026-12-26, so the
     report named them; now it names a starter without one, such as a player with no past
     games.
   - For each bench player, starting him in place of the starter `start-sit` would take
     out is checked, and a swap that raises the chance to win by half a percentage point
     or more (`MIN_GAIN`) is listed as a riskier or a steadier choice. With spreads that
     depend only on position and projection size, two players seldom differ enough in
     risk to make up for fewer points, so the list is usually empty.
   - A week without an opponent is skipped, as the review reads Sleeper's matchups. The
     game against the median and best-ball leagues followed on 2026-12-24, below. From
     2026-12-25 a league that cuts the lowest score each week gets the chance to survive the
     week's cut in its place
     ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290), with guillotine
     leagues above).

   The check against past seasons followed on 2026-12-26
   ([#76](https://github.com/JustinGOrefice/SportsTools/issues/76)): `sportstools backtest`
   pairs the teams of each made-up league, each starting the lineup `start-sit` sets, and
   grades the chance to win the favourite is given against which lineup scored more. Over
   the 2013 to 2026 seasons, 241 weeks and 28,920 games with 20 leagues a week, the
   favourites were given 62.3% and won 61.5% (-0.8 ± 0.7), and the spread of each game's
   gap fitted best at 1.07 times its size (1.01 to 1.14); seed 2 gave -0.6 ± 0.65 and 1.06.
   A quarterback's miss and his own receivers' and tight ends' had a link of +0.35 ± 0.02
   over 6,158 pairs, and the two quarterbacks of one game +0.29 ± 0.10, where the chance to
   win uses `SAME_GAME_LINK`, 0, which was measured only on pairs who can meet in a
   start/sit call. That looked like the likely reason the chance runs a little high. No
   setting was changed: that is the owner's call. The check leaves out team defences,
   injuries and late scratches, the median game, best-ball leagues, two-week rounds and
   games under way.

   The links were measured by position on 2026-12-26
   ([#326](https://github.com/JustinGOrefice/SportsTools/issues/326)), with
   `scripts/position_links.py` on the backtest's code: every two rostered players in one
   game over the same 241 weeks, half-point scoring and the usage model. A quarterback came
   out at +0.36 ± 0.02 with his own receivers (9,757 pairs) and +0.27 ± 0.03 with his own
   tight ends (4,806), the two quarterbacks of one game at +0.23 ± 0.04 (2,263), and a
   quarterback at about +0.1 with the other team's receivers and tight ends. Every other
   pair of positions came out within 0.07 of 0. Put into the chance to win, the links that
   are clearly apart from 0 moved nothing: the same 28,920 games still came out at -0.8 ±
   0.7 with a best-fitting team spread of 1.07 (seed 2: -0.6 ± 0.7 and 1.06), and the
   spread of each game's gap came out 0.1% narrower on average. A quarterback and his receivers
   are on the two teams of one matchup in only a few games, and on opposite teams their
   links cancel. So the links are not why the chance runs a little high, and no setting was
   changed.

   What does was found on 2026-12-27
   ([#336](https://github.com/JustinGOrefice/SportsTools/issues/336)), with
   `scripts/matchup_lean.py` on the same 241 weeks and made-up leagues, half-point scoring and
   the usage model. Every margin counts each week as one unit:

   - **Receivers projected high run too high.** Between two starting receivers a projected
     difference of 1 point was worth 0.85 ± 0.07 points, 0.85 in 2013 to 2019 and 0.86 in 2020
     to 2026. Running backs (1.01 ± 0.06) and quarterbacks (1.06 ± 0.12) were in line, and tight
     ends came out at 0.90 ± 0.10. Only the third of the receivers' starts projected highest
     fell short, by 0.62 ± 0.30 points. It goes with the last game: with the projection held
     level, a receiver finished 0.07 ± 0.02 points lower for each point his last game was above
     his average, in both halves of the seasons, and running backs and quarterbacks did not. So
     the usage model seems to lean on a receiver's last game too hard. The usage decay was one
     setting for every position then. Phase 7 has what a receivers' own does.
   - **Starters miss further than their spreads say**, by 3% ± 1%. A spread covers a five-point
     step of the projection, and players in the upper half of a step miss 1.07 times as far as it
     says, those in the lower half 0.99 times. Starters sit high in the 5 to 10 step.
     `MODEL_SPREAD_SCALE`, 0.99, is about a third of it. With spreads read off a line between the
     steps' averages, and no setting, starters missed 1.01 ± 0.01 times as far.
   - **Why the start/sit calls look right all the same.** One player's score has a peak and a
     long upper tail, so a call between two comes out right more often than a normal curve says:
     with every projection and spread made right, the calls fit best at 0.95 times their
     spreads. A sum of eight has hardly any of that, and lineups fit best at 1.00. In the calls
     it hides the two faults above, and in the chance to win nothing does. So a setting fitted on
     calls is a little narrow for lineups.

   Each change was fitted on one half of the seasons and tried on the other. The margins on how
   far it moves the chance leave out how far the fit itself could be off:

   | Change | The chance to win, won less given | The start/sit calls, right less stated |
   |---|---|---|
   | As it is | -0.8 ± 0.7 | 0.0 ± 0.4 |
   | Spreads read between the steps | -0.6 ± 0.7 | +0.3 ± 0.4 |
   | Receivers' differences narrowed | -0.3 ± 0.7 | +0.6 ± 0.4 |
   | Both | -0.1 ± 0.7 | +0.8 ± 0.4 |
   | Every lineup's spread widened, by 1.08 and 1.05 | -0.2 ± 0.7 | not used there |

   The line between the steps had no spread setting on it here. Since 2026-12-28 the script gives
   it the one in use, which takes about 0.1 off what it does: "Both" now comes out at -0.2 ± 0.7.

   None of them is clearly a better forecast of who wins. The log loss came out lower with each,
   by 0.0004 ± 0.0004 for the receivers, but a margin that counts how far the fit could be off as
   well holds 0. In scratch code, lineups set with the receivers narrowed scored 0.01 ± 0.02
   points more, which is nothing. Seed 2 gave the same
   reasons from a smaller lean (-0.4 ± 0.7), and no points a reception the same as half a point
   (-0.8 ± 0.7). With a full point, whose setting is 1.03, the chance is in line as it is (-0.3 ±
   0.7), though the receivers' slope is the same (0.87 ± 0.07).

   Checked in scratch code that is not kept, and ruled out: chance (with 120 leagues a week and
   every pairing, -0.8 ± 0.4), scores that rise and fall together across a week's games, ties,
   empty slots, the flex slot, the closing betting lines, and players who took the field without
   a statistic. The runs of 2026-12-26 above used nflverse's ids in place of Sleeper's, which is
   why their seed 2 came out at -0.6: with those ids this replay gives it too.

   The owner chose on 2026-12-27 to put both right when the usage model is fitted again after week
   18, and not to widen lineups' spreads before then, which would cover up the receivers'. Phase
   7, "Fitting the usage model's settings again", says what to try. Until then no setting is
   changed.

   Three things found on the way, none of them a reason for the lean by more than about 0.1
   points. Kickers were projected too far apart: 1 point between two was worth 0.39 ± 0.17, and
   the third projected highest fell 1.74 ± 0.32 short, which a harder pull has since put mostly
   right ([#349](https://github.com/JustinGOrefice/SportsTools/issues/349); Phase 7, Kickers). In scratch code, starters
   with fewer than four past games fell about 1.5 points short, and the backtest does not cut a
   questionable player's projection as the weekly commands do.

   The game against the median and best-ball leagues followed on 2026-12-24
   ([#251](https://github.com/JustinGOrefice/SportsTools/issues/251), under #76). None of
   the owner's leagues plays either, so both were kept lean and tested with made-up
   leagues only:

   - In the regular season of a league that also plays each team against the median,
     `matchups` gives the chance to finish in the top half of the week's scores, which
     wins that game, with the lineup as set and with the start/sit changes. Every team
     counts as the chance to make the playoffs counts it this week, as its lineup is set
     with the points so far, and the week is played out 20,000 times from that
     simulation's fixed seed, with the same top half. In the playoffs the game is still
     said to be left out. `exposure` does not work it out, since it needs the starters
     alone.
   - In a best-ball league Sleeper starts each team's highest-scoring lineup once the week
     is over, so the chance to win is for each team's best lineup. Every player on the
     starting list or the bench counts as a starter does above. In each of 5,000 runs from
     a fixed seed, each player's score is drawn around that, independent of the others,
     and each team's best lineup is found from the draws as the start/sit engine fills
     slots, exactly. The run goes to the higher best lineup, a tie counting as half. The
     report gives the mean and spread of each team's best lineup over the runs, lists
     every player who can score in place of the starters, and says there is nothing to
     choose. The chance is for this week alone, also in a playoff round over two weeks,
     which the report says, and a week whose every game has kicked off is left to
     Sleeper. A best-ball league's game against the median was left out at first, since
     it needs every team's best lineup drawn; it followed on 2026-12-25, below. `exposure`
     still leaves best-ball leagues out, since nobody sets their starters.

   A best-ball league's game against the median followed on 2026-12-25
   ([#269](https://github.com/JustinGOrefice/SportsTools/issues/269), under #76), tested
   with made-up leagues only. In the regular season of a best-ball league that also plays
   the median, `matchups` gives the chance to finish in the top half of the week's scores
   from the same 5,000 runs as the week's game. Every other team's players are counted and
   drawn as above, from a seed of their own so that the week's game keeps its draws, and
   each team scores its best lineup of the draws. A tie at the line between the halves
   shares the places left above it among the teams level there. Each run then finds a best
   lineup for every team, which takes a few seconds in a league of 12. In the playoffs the
   game is still said to be left out.

   The Matchup tab shows both with no change of its own, since it shows the command's
   lines. Neither has been run against a real league.

   It was run against the owner's leagues on 2026-12-11, in a week whose Thursday game
   had been played. The sums held, players in that game counted at their points, and a
   league in which the owner has no players was skipped. Every swap a bench player
   offered lowered the chance to win, the best of them by under one percentage point, so
   none was listed. One fault showed and was fixed the same day: the opponent's table was titled
   with a possessive, which reads badly after a team name ending in "s". No result of
   that run is recorded here.

   The web app gained a Matchup tab on its league page the same day, which Phase 4
   records. It shows what the command prints, in the command's words.

   A playoff round over two weeks followed on 2026-12-12 (#76), because the owner's
   leagues play them:

   - When the league's `playoff_round_type` makes this week's round last two weeks, as the
     chance to win the title reads it, and Sleeper's matchups pair the same two teams in
     the round's other week, the chance to win is for the round. The other week's gap and
     its variance are added to this week's, the weeks independent, as the title chance adds
     them. A test holds the two to the same figure in each week of a final.
   - The other week counts at Sleeper's points once every game of it has been on for as
     long as a game lasts, as set with the points so far while they are on, and, before
     anyone has set a lineup for it, with the lineup the start/sit engine would set for
     each team, with today's injury statuses. The headline gives that week's score in the
     order the weeks are played, and after the first week says how far ahead or behind the
     second one starts.
   - The chance with the start/sit changes and the riskier or steadier choice are weighed
     over the round too, so a team far behind after the first week is shown the bench
     players who can swing high.
   - When Sleeper pairs other teams in the round's other week, the chance is for this week
     alone and the report says so. `exposure`, which needs this week alone, reads nothing
     for the other week.
   - The code the title chance shares counted any week before the one looked at at
     Sleeper's points. With `matchups --week` ahead of the current week, that week may
     still be on, so a week now counts at Sleeper's points only once its games are over,
     and as set until then. The title chance always looks from the current week, whose
     earlier weeks are over, so its figures do not change.

   The Matchup tab shows it with no change of its own, since it shows the command's lines.

   The owner's test after week 14 of a round over two weeks found the first week's points
   added up nowhere in the round's view, so on 2026-12-17 (#76):

   - `matchups` gives the round's score so far, Sleeper's points for every starter whose
     game has kicked off in either week, and says which week is still to play. It is left
     out until a game of the round has kicked off.
   - It gives the projected round total too: the two weeks' projected scores added, their
     spreads added as squares, since the weeks are independent.
   - `playoffs` gives each match's points so far, over the weeks of its round that have
     kicked off, in the next match of the headline and in the bracket.

   The Matchup and Playoffs tabs show the same lines. Neither has been run against the
   owner's leagues yet.

   Once every game of a week had kicked off, `matchups` left the week to Sleeper. In the
   first week of a round over two weeks that hid the round's score so far, its projected
   total and the chance to win it, though the second week was still to set, so on
   2026-12-21 (#76):

   - In either week of a round over two weeks, `matchups` keeps the round in view once
     every game of the week has kicked off. The owner chose to keep it in the round's last
     week too, where the games under way decide the round, rather than leave the live score
     to the Playoffs tab.
   - In place of the riskier or steadier choice it says the lineup is locked, and in the
     first week that the next week's lineup is still to set. It says the lineup is locked
     whenever every starter's game has kicked off, too, where it used to say that no bench
     player raised the chance to win.
   - A round of one week, and a week whose other week Sleeper does not pair the same two
     teams in, are still left to Sleeper once every game of the week has kicked off.

   The Matchup tab shows it with no change of its own. It has not been run against the
   owner's leagues yet.

   `matchups` still said "Sleeper lists no opponent for this team this week." for a team
   whose lineup decides nothing, where start/sit gives its reason, so on 2026-12-21 (#76)
   the owner chose start/sit's words for it:

   - In a week of the league's playoffs, a team Sleeper lists no game for, while it pairs
     other teams, has a bye or is out, and after the league's last playoff week its season
     is over. The rule and its words are the lineup alerts', in `lineup/alerts.py`, which
     start/sit reads too.
   - Both are said before the week is left to Sleeper, so they hold once every game of the
     week has kicked off. In the playoffs the week's matchups are now read then too, which
     is one more call to Sleeper. Before the playoffs nothing more is read, as before.
   - The old words stay for any other week without an opponent: one outside the playoffs,
     or a playoff round Sleeper has not paired yet, which start/sit still gives calls for.
   - `exposure` leaves such a league out with the same words, since it reads the matchups
     the same way.
   - A team of only reserve and taxi players has nobody to start, so the matchup says it has
     no players, as start/sit and the alerts say before they look for a game. Until then
     the matchup counted those lists as players.

   The Matchup tab shows it with no change of its own. It was tested with made-up leagues
   only. No result is recorded here.

   The chance to win the title followed on 2026-12-11, in
   `src/sportstools/lineup/playoffs.py`, with `sportstools playoffs` to show it:

   - It follows each team through the winners bracket Sleeper documents at
     `/league/<league_id>/winners_bracket`. The games for third and fifth place come from
     losers, so the title game is found as the last match a team reaches by winning, which
     rests only on the fields the documentation describes.
   - A match goes to the team that scores more over its round, and a team's score in a
     week is normal as the chance to win a matchup has it. The weeks and the rounds are
     independent, so the chance to reach each match and win it is worked out exactly
     through the bracket. For one week it gives what `matchups` gives for the lineups as
     set, which a test holds it to.
   - This week counts as the lineups are set, with the points so far. A later week counts
     every team with the lineup the start/sit engine would set, yours included, with
     today's injury statuses. A week of a round already played counts at Sleeper's points.
   - A round lasts one week or two by the league's `playoff_round_type`, which Sleeper
     sends with the league's settings: 1 makes the final two weeks long and 2 every round.
     The documentation does not describe the settings, so this was read from the owner's
     leagues, where a league with the value 2 repeated its first round's games over two
     weeks.
   - With points still to be scored, a round's chance is kept off 0 and 1, so a figure
     shown as certain means the games are over.
   - Before the playoffs Sleeper fills the bracket from the standings as they are, and the
     report says the games still to play can change it.

   It was run against the owner's leagues on 2026-12-11, the Friday of week 14. A league
   whose first round of two weeks had begun was figured over both weeks, a league whose
   bracket left the owner's team out on the standings of the day said so, and a league in
   which the owner has no players was skipped. That league's week 14 alone gave the
   `matchups` figure to six places. No result of that run is recorded here.

   The web app gained a Playoffs tab on its league page the same day, which Phase 4
   records. It shows what the command prints, in the command's words.

   The chance to make the playoffs followed the same day, in
   `src/sportstools/lineup/race.py`, and `sportstools playoffs` and the Playoffs tab
   show it while the regular season has games left:

   - The standings are each roster's wins, losses, ties and points, as Sleeper documents
     them. Teams rank by record, then by points scored. Sleeper fills its bracket from the
     standings before the playoffs, so the bracket checks the ranking: when its teams, or
     those with a bye, are not the top of the standings so ranked, the chance is left out
     and the report says why.
   - The games still to play are the pairs in Sleeper's matchups for each week left, which
     Sleeper lists ahead of time. Each team's score in a week is normal as the chance to
     win a matchup has it, this week as set and a later week with the lineup the
     start/sit engine would set. Two teams that play each other have their scores linked
     through the players they share an NFL game with.
   - The points that break a tie leave no exact sum, so the rest of the season is played
     out 20,000 times, from a fixed seed. A team is shown at 0% or 100% only when its wins
     alone settle it, which is worked out from the wins each team has and can still add.
   - The standings hold a week's results once Sleeper has scored it, so the number of
     games they hold says whether this week is still to play. When the teams' counts
     differ, or match neither, the chance is left out.
   - A league that plays each team against the median counts that game too: a win for the
     top half of the week's scores. None of the owner's leagues plays one, so that has
     not been checked against Sleeper's standings. A league with divisions is left out,
     because how they seed the bracket is not documented.
   - From 2026-12-25 a league that cuts the lowest score each week gets the chance to be the
     last team left in place of the chance to make the playoffs and to win the title
     ([#290](https://github.com/JustinGOrefice/SportsTools/issues/290), with guillotine
     leagues above).

   Sleeper sends a `playoff_seed_type` with the league's settings, which the
   documentation does not describe. The owner's leagues with 0 and with 1 both seeded
   their brackets by record and then points. On 2026-12-11 the owner confirmed in the
   Sleeper app that the league sending 1 re-seeds its bracket after each round; the
   others send 0. Re-seeding pairs the best seed left with the worst, which the path
   through the bracket as drawn does not follow. A bracket of two rounds, like the
   owner's league of four playoff teams, plays the same games either way, so its chance
   is given. In a re-seeding league with more rounds, the title chance is left out while
   it is open, with the reason, and the chance to make the playoffs is still given, since
   re-seeding does not change who makes them. A team that is out, and the winner of a
   final already played, are named as before.

   The re-seeding rule was then checked against Sleeper's brackets
   ([#66](https://github.com/JustinGOrefice/SportsTools/issues/66)). On 2026-12-17 the
   owner ran `scripts/check_reseeding.py`, which reads only Sleeper's documented read-only
   endpoints, over the other leagues of the people in the owner's leagues, the owner's own left
   out, from the 2022 to 2026 seasons, with brackets of six or eight teams. It seeds each
   league from its standings, by record and then points, and compares each round after the
   first with two rules: the best seed left against the worst, and the bracket as drawn. In
   nine re-seeding leagues with a bracket played, three rounds paired differently under the two
   rules, and Sleeper paired the best seed left with the worst in all three; no round
   fitted neither rule. Two games among teams that had lost, where the rules differed, did
   the same. In twelve leagues sending 0 with a bracket played, the five such rounds all
   kept the bracket as drawn. In the re-seeding leagues counted, the first round was drawn
   as usual, with byes for the best seeds, and Sleeper set a later round's teams once the
   round before ended, with no sources. Three deciding rounds is a small sample, so the
   rule rests on it and on what the owner saw in the Sleeper app, not on any documentation.
   The script prints only counts and anonymous labels, and none of its output is recorded
   here.

   With that rule, the title chance in a re-seeding league of more than two rounds follows
   the re-seeding: the first round is played as Sleeper drew it, and each round after it
   goes over every set of teams that may be left, each with its chance, paired best against
   worst, which is still exact. A round Sleeper has filled is played as it stands. The
   seeds are the standings by record and then points, and the bracket's first round must
   match them, teams, byes and pairs. The title chance is left out, each time with its own
   reason, when it does not, when the league has divisions, when Sleeper does not say how
   many teams make the playoffs, and when the bracket's rounds do not pair the teams left
   in them, as in a ladder. Until Sleeper names the teams on a bye there, a team in none of the
   bracket's matches is told so since 2026-12-31, not that it is outside the bracket. A round
   whose teams are not set yet has no match to name, so
   the next match and the bracket's lines wait for Sleeper to set them; the table of each
   team's chance is given. Before the playoffs, each seeding the regular season may end
   with is re-seeded the same way.

   Left out so far: tiebreakers other than points and leagues with divisions
   ([#77](https://github.com/JustinGOrefice/SportsTools/issues/77)), which leaves out the
   title chance in a re-seeding league with divisions too. #77 closed as not planned on
   2026-12-26.

   Sleeper's API documentation, read again on 2026-12-21 for #77, documents neither. The
   page names no tiebreaker, division, seed or standing anywhere. A league's `settings` is
   shown only as a placeholder, `{ settings object }`, with no field described, so
   `divisions`, `playoff_seed_type` and `playoff_round_type` are read from what Sleeper
   sends. A roster's `settings` shows wins, losses, ties, points for and against, the waiver
   position, the waiver budget used and the moves made, none of them described, and no
   division. The users, the matchups and the bracket carry none either. Under #77's rule
   of documented fields only, neither can go further: points stay the only tiebreaker, and
   a league with divisions stays left out, each with its reason.

   It was run against the owner's leagues on 2026-12-11, the Friday of week 14, the last
   week of one league's regular season. The chances added up to the number of playoff
   places and of byes, the bracket Sleeper had filled matched the standings as ranked, the
   league already in its playoffs gave no chance to make them, and the league without
   playoffs was skipped as before. No result of that run is recorded here.

   The title chance before the playoffs took in those seedings the same day. Each run of
   the games left ends in a seeding of the playoff places, and the bracket's places are
   filled from it: Sleeper's bracket, filled from the standings as they are, gives each
   place its seed. The chance through each seeding is exact, as before, and counts by the
   share of the runs that end in it, so a team outside the bracket on today's standings
   has a title chance too. Each pair of teams' chance in a round is worked out once, so
   even the near 18,000 seedings of a made-up league eight weeks from the playoffs took
   about a quarter of a second. To fill the places safely, the bracket must also pair its
   teams as a bracket seeded in that order does: first-round seeds that add up alike, and
   byes that wait for the right winners. When it does not, the chance to make the
   playoffs is left out with the reason, and the title chance uses the bracket as it is.

   It was run against the owner's leagues the same day. In the league in its last
   regular-season week, the bracket passed that check, the title chances added up to one
   and the chances to reach the final to two, and the owner's team, outside the bracket on
   the day's standings, had a chance at the title for the first time. The web app's
   Playoffs tab showed the same lines. No result of that run is recorded here.
3. **Prop lines as projection input.** Player prop markets are a strong signal for the
   start/sit engine. The Phase 5 client reads them one game at a time, and since 2026-12-11
   the promotions read them for a boosted price on a prop, but no projection uses them yet:
   reading them every day is one of the points where "Decisions" moves the odds data off
   its free plan.
4. **Exposure view.** How much rides on one player or one game across every league and every
   open bet. Built on 2026-12-11 in `src/sportstools/exposure/`, with
   `sportstools exposure` to show it and an Exposure page in the web app:

   - Each game still to finish lists the starters in it for and against the owner, in
     every league, with the points each still has to score under that league's scoring,
     and the open bets on it, with the owner's own money on them and what they would win.
     The players who start in more than one of the week's lineups, on either side, are
     listed with their leagues.
   - The points are those the chance to win counts, from the matchups as they stand, so a
     league that `matchups` skips is left out for the same reason. It reads them after
     the week's last kickoff too, so a Monday night game still counts while it is on. A
     starter who will not score as he stands, and a game that is over, ride on nothing.
   - A bet is tied to a game by the day of its kickoff and the teams its game names, by
     nickname, from a table of the NFL's teams in `src/sportstools/odds/teams.py`: every
     team named must play in that one game. A bet that cannot be tied to one game still to
     finish, such as a parlay with legs in two games, is listed apart.
   - It shows where things ride and gives no advice on them: no hedge and no pick.

   Props followed on 2026-12-11. The bet log has a `player` column, which `bets add
   --player` fills and which a moneyline, a spread or a total refuses, and a prop's line
   names him. A prop counts on its player when he starts in one of the week's lineups in
   the bet's game, matched by his full name whatever its case, accents, punctuation or suffix, and
   an NFL prop whose game is in the owner's words, naming no team, is tied to the game
   through him when it kicks off that day. Since 2027-01-02 a suffix counts when the lineups or
   Sleeper's player list have two players in the game whom it tells apart, such as a father and
   a son (#554). A prop on another sport or on several games
   stays apart. A player in two places, lineups and props, is listed with his open
   bets.

   The rest of [#81](https://github.com/JustinGOrefice/SportsTools/issues/81) followed on
   2026-12-17:

   - Each starter is weighed by how far the chance to win his matchup moves with his
     score: the chance if he scores one spread below the points he counts for, and one
     spread above them, with the spread and the same-game link `matchups` uses, over the
     round when it lasts two weeks. His score and the gap between the teams are normal
     together, so the chance once his score is known is exact under those assumptions, and
     nothing is fitted. Within a game the starters who move the chance most come first,
     and players in as many places come by it too.
   - A bet across more than one game, such as a parlay with legs in two games, counts
     whole on each of its games still to finish, with what it would win if every leg wins,
     and apart from the bets on the game alone. Every team its game names must play this
     week, and it must kick off on the day of one of its games, which keeps an open parlay
     of an earlier week out.
   - A prop on a player in none of the week's lineups is listed under his name as well as
     on its game, when it is tied to a game still to finish and no starter of the week
     has his name.
   - `bets player` names the player of a prop already in the log, such as one logged
     before the `player` column.

   Left out so far: a prop in the owner's own words, naming no team, on a player in no
   lineup, which cannot be tied to a game without his team; and a parlay with no leg matched
   to its game, whose words can name a player but no team, which then spans no game it can
   find and is listed under no player.

   Since 2026-12-23 a parlay whose legs are matched to games goes by its legs, as those
   logged from the Promotions page do: each by its own game, kickoff and sport. Its words
   join the games of every leg under the first leg's sport, so a parlay on an NFL game and a
   college team named the Nittany Lions counted on the Detroit Lions' game, and one whose
   first leg was in the NBA counted on no NFL game. It counts on each NFL game of the week a
   leg is on, once, and its line says how many legs are on none or not matched yet. It is
   among the bets on one game alone only when every leg is on that game. The words are used
   only for a parlay with no leg matched.

   Since 2026-12-28 a parlay is also listed under each player one of its matched legs is on
   ([#363](https://github.com/JustinGOrefice/SportsTools/issues/363)). Only a bet's own player
   was read before, and a parlay has none, so a starter with nothing but a parlay on him was
   missing from the players in two places. Each leg goes by its own game, kickoff and sport,
   and its player by the rules for a prop: a starter in that game, or a player in no lineup
   under his name. A leg in another sport or week, on a game that is over, on a team, or on a
   name two starters share is on no player. Two legs on one player list the parlay once. How
   it reads was Claude's choice: the parlays with a leg on a player follow the bets on him
   alone and are counted apart from them, "on all its legs", since their money is not on him
   alone. A parlay counts as a place when the players are put in order, as a prop does.

   It was run against the owner's leagues and bet log on 2026-12-11, the Friday of week 14,
   on the command line and on the web page at a phone's width. The Thursday game, which
   was over, was left out, a player started against the owner in two leagues was listed,
   a bet on another sport was listed apart, and the league in which the owner has no
   players was left out. No result of that run is recorded here.
5. **Trade analyzer.** Rest-of-season value for both sides, set against each roster's needs.
   It builds on the player values in
   [#1](https://github.com/JustinGOrefice/SportsTools/issues/1). Built on 2026-12-19 in
   `src/sportstools/trades/`, with `sportstools trade` to show it:
   - The owner names the trade: `--give` for each of the owner's players and `--get` for each of
     the other team's, by name, part of a name or Sleeper id, in one league. The players to
     get must all be on one team. Sleeper's documented API lists only completed
     transactions, so there is no proposed trade to read.
   - Each team is set against its own roster. The trade is worth what it adds to the
     team's best lineup, summed from this week to the league's last week of playoffs, with
     each week's lineup as the start/sit engine would set it, the measure a waiver pickup
     is valued by. Its spread comes from the players who join or leave a lineup, and the
     verdict uses the start/sit calls' coin-flip range: worth making, not worth making, or
     too close to call. The other team gets the same figures and a verdict of its own.
   - A team left over its roster limit drops the player whose loss costs least, never one
     it gets. A team whose roster was full and that ends up with open spots fills each with
     its best waiver target, if one is worth adding; a team with open spots already gets no
     pickup counted, because one worth making is worth making without the trade. A player
     on a reserve or taxi list counts in no lineup, and goes on the same list at his new
     team if it has room there.
   - When a player in the trade has played this week, the trade counts from next week.
   - Each player's value above a replacement player is shown beside the figures: what he
     is worth to any team in the league, whatever its roster.
   - In a dynasty league the later values count too: those got and picked up less those
     given and dropped. A trade that does not clearly add points this season is worth making
     when it adds at least 60 points this season and after it together, the stash margin (17
     until 2026-12-27).

   The web app's Trade tab followed on 2026-12-20
   ([#148](https://github.com/JustinGOrefice/SportsTools/issues/148)), as Phase 4 records,
   and its Values tab the same day
   ([#178](https://github.com/JustinGOrefice/SportsTools/issues/178)).

   Between seasons a dynasty league's trade is judged on its later values alone since
   2026-12-23 ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)), as "Player
   values" records.

   A dynasty league's rookie picks can be named and count since 2026-12-23
   ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)), as "Player values" records
   too.

   Since 2026-12-31 each team counts only the weeks that may still bring it first, second or
   third place ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)), as Phase 3
   records.

   Left out so far: waiver budget, which has no value yet. The command was first run against the
   owner's leagues on 2026-12-23, for trades with rookie picks in them.
6. **Draft assistant.** Sleeper's API exposes draft picks as they happen. The owner chose on
   2026-12-26 what it covers: snake and linear drafts, both full drafts and dynasty rookie
   drafts, with auctions left out; the best players still there by the league's values, with
   what each adds to the owner's lineup and no guess at who will last to his next pick; values
   resting on last season's games before a season, as week 1 does; and a command that can
   follow a draft as it happens. `sportstools draft` does that
   ([#333](https://github.com/JustinGOrefice/SportsTools/issues/333)), as the [Draft
   assistant guide](wiki/Fantasy-Football.md#draft-assistant) describes, and the web app's
   Draft page shows the same and follows the draft
   while it is open ([#332](https://github.com/JustinGOrefice/SportsTools/issues/332)). Since
   2026-12-27 the board ranks players by a forecast of its own until the season begins, rookies
   who have yet to play among them ([#331](https://github.com/JustinGOrefice/SportsTools/issues/331)),
   and since 2027-01-02 it keeps it for a player with no game to go by until his NFL team has played
   ([#612](https://github.com/JustinGOrefice/SportsTools/issues/612)), as "Player values" records.
7. **Weekly brief in plain language.** A short written summary of each league's calls,
   generated with the Claude API. The weekly digest
   ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)) sends each league's week
   in one notification in the engine's words, as Phase 4 records: how many start/sit
   changes there are and the points they gain, the chances to win the matchup and the
   title, and how many lineup alerts there are. The owner chose on 2026-12-26 that it covers
   the need, so a summary written with the Claude API is not needed.
8. **Daily fantasy lineup optimizer.** FanDuel and DraftKings are understood to offer salary
   downloads and lineup uploads as CSV files, which would be a sanctioned way to exchange data
   with them. Confirm that, and Pennsylvania's fantasy contest rules, before building. Both
   were read on 2026-12-26, in a comment on
   [#11](https://github.com/JustinGOrefice/SportsTools/issues/11) that waits for the owner.
9. **More platforms and sports.** Yahoo leagues, through its documented API. Its terms were
   read on 2026-12-26, in a comment on
   [#10](https://github.com/JustinGOrefice/SportsTools/issues/10) that waits for the owner. ESPN's
   fantasy API is undocumented, so it is ruled out ("Projection sources"). The betting side
   already works for any sport the odds provider carries.

## Architecture

```
src/sportstools/
  sleeper/       Sleeper API client, cached and rate-limited, and the daily player-list
                 fetch
  projections/   projection sources behind one interface; scoring under league rules
  lineup/        lineup optimizer, start/sit confidence, the alerts on a lineup as set,
                 the chance to win a matchup, and the chances to make the playoffs and
                 win the title
  waivers/       free-agent ranking, drop candidates, bid suggestions
  values/        each player's worth above a replacement player in a league, the age curves
                 a dynasty league's later seasons use, and the rookie picks its teams hold
  trades/        a trade's worth to both teams in it, from each team's lineups
  exposure/      what rides on each game across the leagues and the open bets
  review/        past lineups graded against the best there were and the tool's own,
                 the draft's picks against the going rate, the trades and the waiver moves,
                 and the HTML page of each
  odds/          odds provider client and odds maths
  promos/        promotion types and the optimizer for each
  smart_bets/    prices that beat the fair price, and the stake for each
  backtest/      past weeks replayed to grade the projections and the confidence
  bets/          bet log, bankroll rules, closing-line value
  api/           FastAPI service
  backup/        dated archives of the bet log, the promotions and the bankroll rules
  push/          web push, the lineup alerts before each round of kickoffs, the weekly
                 digest, and the notification that a backup or a watch needs a look
  cli.py         the command line
  services.py    what the nightly backup and each watch last did, and the line on each
  clock.py       the time now, for the command line, the service and its login
  config.py      settings from the environment and `.env`
  weekly.py      which week or season it is, and one week's lineup, waiver, value, trade,
                 alert, matchup, playoff and exposure work, shared by the CLI and the
                 service
  betting.py     the promotions and smart bets work, shared the same way
  store.py       SQLite: backtest runs, login sessions, push devices, what was sent and
                 the forms that logged a bet
  places.py      where each league tool's notes send the owner next, on the command line
                 or in the web app
  outline.py     a report's indented lines read as an outline, for the web app and the
                 HTML pages
web/             React and TypeScript PWA
```

- The engine is a library of typed, tested functions. The CLI, the API and the web app are
  thin layers over it.
- Every outside data source sits behind an adapter, so a provider can be replaced.
- Tests never call a live service, apart from the few behind the `integration` marker,
  which run only when asked for. Since 2027-01-01 CI runs nflverse's once a week, as the owner
  chose ([#450](https://github.com/JustinGOrefice/SportsTools/issues/450)). Sleeper's and The
  Odds API's stay manual.
- Responses are cached, because odds providers charge by request.

## Phase 0 findings

These come from the providers' own pages, read on 2026-12-10. Quotation marks show a page's
own words. Nothing here is legal advice.

### Sleeper

| Question | What Sleeper's API documentation says |
|----------|----------------------------------------|
| Who may use it | It is "a read-only HTTP API that is free to use for non-commercial purposes". Commercial use needs a licence from Sleeper |
| Login | None: "No API Token is necessary, as you cannot modify contents via this API" |
| Rate limit | "A general rule is to stay under 1000 API calls per minute, otherwise, you risk being IP-blocked." The first draft's figure was right |
| Player list | The call is "intended only to be used once per day at most". The response is about 5 MB and is meant to be stored |
| Attribution | Asked for only where the trending data is used |
| Projections | Not documented |
| League settings, tiebreakers and divisions | Not documented. A league's `settings` is a placeholder with no field described, and the page names no tiebreaker or division anywhere (read again on 2026-12-21, for [#77](https://github.com/JustinGOrefice/SportsTools/issues/77)). The page carries no date of its own |

Sleeper's General Terms of Use, last updated 2026-11-17, are stricter than the documentation
and do not mention the API. They prohibit crawling or scraping the Services, and getting data
from them "through any automated means, bot, script, spider, robot", in both cases "without
the express written consent of Sleeper". They define the Services as Sleeper's mobile apps
and website.

This roadmap reads the published documentation as Sleeper's written permission for the
documented endpoints, used non-commercially and within the limits above. Neither page says
this outright, and only Sleeper can settle it. The owner accepted the reading on 2026-12-10.
Two rules follow from it:

- Only documented endpoints are called. The projections endpoint is not documented and
  nothing grants permission for it, so it is ruled out unless Sleeper consents in writing.
- No Sleeper login, token or session is ever used, because the Terms prohibit giving account
  access to a third-party tool.

#### Read again on 2026-12-27

Sleeper updated its terms on 2026-12-22. The owner read them again, and asked for the
alternatives to its API to be researched. The quotes from the terms were checked against the
page's own text, and the earlier versions were read from the Internet Archive's copies.

What the terms say now:

- Section 12.3: "No third-party is authorized to access, use, scrape, crawl, query, or retrieve
  any data or content from the Services", "except pursuant to a separate written agreement
  executed by Sleeper, or other approval given by Sleeper, expressly authorizing that access". A
  user's own permission is not enough, since Sleeper's "must be obtained independently and
  directly from Sleeper".
- Section 12.1 binds the user too. "Without the express written consent of Sleeper" there is to be
  no automated reading, and none by hand "at a scale, frequency, or systematic pattern
  inconsistent with ordinary individual human use". It counts a "tool not developed or expressly
  authorized by Sleeper" as a third party. Another item bars copying the Services and what is
  posted there, "information about or regarding other people that use our Services" included, and
  names no exception.
- Section 12.2 lets Sleeper suspend or end an account that gave a third party access.
- The terms still do not mention the API, and its documentation does not mention the terms.

Whether the documentation is the approval that section 12.3 asks for:

- **For it.** The clause is not new. It came with the terms of 2026-07-14, as section 11.3, when a
  signed agreement was the only exception. Those of 2026-07-24 added "or other approval given by
  Sleeper", and the clause has read the same since. The reading of 2026-12-10 went by the terms of
  2026-11-17, which had it too, and did not record it. Sleeper has reworded the introduction to its
  API documentation twice since July: on 2026-08-11 to limit "free to use" to "non-commercial
  purposes", and on 2026-10-21 to give an address for commercial use. So it kept the offer for
  non-commercial use while the clause was in force.
- **Against it.** The approval has to authorize the access expressly, and the documentation does
  not mention the terms or the clause. Section 21.1 says that the terms replace all earlier
  "representations" and "arrangements of any nature" on the same subject.
- One project asked Sleeper this on 2026-07-21 and again on 2026-08-11. Its notes end that day,
  with no answer by then. No report was found of a tool that was blocked, refused or approved.

So the owner's reading of 2026-12-10 can be argued for and is not confirmed. The owner has a draft
of an email that asks Sleeper, and chose on 2026-12-27 to go on reading the documented API
meanwhile, within the rules above. If Sleeper objects, the reading stops.

What could take the API's place:

| Alternative | What it keeps | What it lacks or costs |
|-------------|---------------|------------------------|
| League data entered by hand | Lineups and start/sit from the owner's own team. The opponent's starters give the matchup odds, and the names already taken give basic waiver help | 10 to 30 minutes a week, an estimate. Trades, playoff odds and a guillotine league's survival need every team's roster. The terms limit copying by hand too, so the email asks about it |
| [MyFantasyLeague](https://api.myfantasyleague.com/2026/api_info), from 2027 | The only host found with a documented API and all three of the owner's formats, guillotine among them | About $265 a year for three leagues at 2026 prices, every league-mate moving, and rosters and picks entered by hand. Its API page allows use in "almost any way" but forbids "Harvesting league and/or user data", and its general terms bar data gathering, so it has to be asked first |
| [Fleaflicker](https://www.fleaflicker.com/api-docs/index.html), from 2027 | The redraft and dynasty leagues, free, with a documented API | No guillotine league was found. Neither its documentation nor its terms say what use of the API is allowed |
| nflverse, for the player list and the calendar only | Names, positions, teams, injury reports, reserve lists, depth charts and the week, under CC BY 4.0. It has been built twice a day in season since 2026-12-11, at 2 AM and noon Eastern | Nothing about a league, no trending adds, and no promise that a game's inactives are in it before kickoff. Some of its fields come from Sleeper, and its depth charts from ESPN |

- Not usable: ESPN and CBS, where searches found no official API, and Disney's terms bar automated
  access to ESPN. Yahoo's terms bar use in connection with gambling. Fantrax's own pages on its
  API and its terms could not be read. No service was found that has Sleeper's approval and gives
  a user their own league back.
- If Sleeper refuses, the order is Claude's suggestion: stop the watches, take the player list
  and the calendar from nflverse, read a league file that the owner keeps by hand, and move the
  leagues only if their members want to. None of it is built, and it gets an issue of its own
  before any code changes.

### Projection sources

No source found is free, documented and at the statistic level all at once.

| Source | Free | Documented | Weekly projections at the statistic level | Terms |
|--------|------|------------|-------------------------------------------|-------|
| nflverse player and team statistics, snap counts, schedules, weekly rosters and injuries, through `nflreadpy` | Yes | Yes | No. These are results, not projections | CC BY 4.0, which asks for attribution |
| nflverse `load_ff_rankings` (FantasyPros consensus rankings) | Yes | Partly | No. A rank and one points figure whose scoring is not documented | Unclear. The data is collected from FantasyPros, whose site terms allow "a single copy made for personal use only" |
| nflverse `load_ff_opportunity` | Yes | Yes | No. Expected points for games already played | CC BY-SA 4.0 |
| Sleeper's projections endpoint | Yes | No | Yes | Ruled out above |
| FantasyPros API | A free key is described as returning sample data for "non-production use". Live data appears to need a membership at $8.99 a month | Yes, but the documentation pages could not be opened | Yes, according to its marketing page | Personal, non-commercial use. One call a second and 100 a day. It also forbids building "a service or product that competes with any service or product of FantasyPros" |
| ESPN's fantasy API | Yes | No | Not checked | Ruled out as undocumented |
| `ffanalytics` | Yes | Yes | Yes, by scraping other sites | Ruled out, because it scrapes |
| MySportsFeeds, Fantasy Nerds, SportsDataIO | No | Yes | Yes | From $5 a month plus an add-on, $499 a year, and a trial with scrambled data |

The first draft's starting point, the nflverse rankings data, is not at the statistic level
and its licence is unclear, so it is not used.

The recommendation is to build a baseline projection in Phase 2 from nflverse results: recent
per-game statistics weighted towards the latest weeks, adjusted for snap share, injuries and
the team totals implied by the betting lines in the nflverse schedule data. It is the only
route that is free, documented and openly licensed. It will be weaker than a professional
projection when a player's role changes, and it makes Phase 2 larger. The FantasyPros API is
the backup if the owner accepts the cost and the clause on competing products.

`nflreadpy` 0.1.5 installs and imports on Python 3.15.2 on Windows, with polars 2.2.0. That
was tested in a throwaway environment. It became a dependency in Phase 2.

Phase 2 added one more source. nflverse identifies players by their NFL id and Sleeper by
its own, and Sleeper's player list carries the NFL id for only a small share of players.
The link comes from DynastyProcess's player id table, which `nflreadpy` reads with
`load_ff_playerids`. Its repository is licensed GPL-3.0 and states no separate terms for
the data. That licence puts its conditions on passing a work on, and the table is only
downloaded and used on the owner's machine, and by CI's weekly run of nflverse's tests, which
keeps no copy: it is never committed or redistributed.

nflverse's snap counts are "provided by Pro Football Reference", by [nflreadr's page for
them](https://nflreadr.nflverse.com/reference/load_snap_counts.html), and that is one of
Sports Reference's sites, which are ruled out as a source themselves ("Ruled out for these
needs"). On 2027-01-01 the owner chose to go on using the snap counts, on nflverse's licence
([#370](https://github.com/JustinGOrefice/SportsTools/issues/370)). What was read on
2026-12-28 follows. It is a reading of the text, not legal advice:

- [Sports Reference's terms](https://www.sports-reference.com/termsofuse.html), last updated
  2023-05-19, bar using material from its sites for training or prompting artificial
  intelligence models, including to support "machine learning methods used to predict,
  classify, label, or score inputs into the models". They also bar automated collection
  without written permission, and a database that competes with theirs.
- They welcome "sharing, using, modifying, repackaging, or publishing data found on individual
  SRL webpages", with credit, "whether for commercial or non-commercial purposes".
- They are written for people who use the site, and do not say whether they reach someone who
  gets the data from another publisher.
- nflverse publishes its data under CC BY 4.0, which covers only rights that nflverse has
  "authority to license". None of its pages that were read mentions permission from Pro
  Football Reference. Its `nflverse-pfr` repository was not read.

So whether Sports Reference's terms reach this use stays unanswered, and neither nflverse nor
Sports Reference was asked. Whether the draft picks in nflverse's player table, which the
rookie values use, come from the same site was not checked.

### Odds providers

| Provider | Free quota | FanDuel and DraftKings | Other books for a consensus | Player props | Terms and limits |
|----------|------------|------------------------|-----------------------------|--------------|------------------|
| The Odds API | 500 credits a month | Yes | Seven more in its US region, and Pinnacle in its EU region | Yes, one event at a time. The free plan lists "All betting markets", and a key on it read one game's player points on 2026-12-11, as Phase 5 records | Storing the data "indefinitely" and showing it in an app are allowed. Reselling it as a data product is not |
| SportsGameOdds | 2,500 objects a month, ten requests a minute, prices up to ten minutes old | Yes | Yes, without Pinnacle | Yes | The free plan is "For testing, prototyping, and initial development", and stored data must be deleted when the account ends |
| TheRundown | 20,000 data points a day, up to 200,000 a month, prices five minutes old | Yes | BetMGM only | No | Free for "internal business or personal use". Its terms page could not be opened |
| OddsPapi | 250 requests a month | Not guaranteed on the free plan | Not stated | Paid plans only, as far as its page shows | No resale as a standalone product |
| odds-api.io, OpticOdds, SportsDataIO | No usable free tier | | | | New free keys paused, sales contact only, and scrambled trial data |

The recommendation is The Odds API, with SportsGameOdds as the backup. Its API host is
`api.the-odds-api.com`. The other books are used only as prices for the consensus. The tool
recommends bets only at FanDuel, DraftKings and, since 2027-01-01, BetMGM.

How The Odds API counts usage decides how the Phase 5 client is built:

- Listing sports and events is free.
- A call for moneylines, spreads and totals costs one credit for each market in each region,
  and one call returns every NFL game.
- An event's player props cost one credit for each market returned in each region.
- Naming up to ten books in place of a region counts as one region, which is how Pinnacle is
  added without paying for the EU region.
- Historical odds cost ten times as much and are on paid plans only.

Fetching the three main markets three times a week costs about 39 credits a month. Four prop
markets for five games a week costs about 88 more. Ten prop markets for those games, with a
second region for the main markets, brings the total to about 300.

### Sportsbook terms

The Pennsylvania sportsbook terms of FanDuel and DraftKings could not be opened by an
automated reader, because both sites refuse them. The owner read them in a browser on
2026-12-10 and found nothing in them against this plan:
[FanDuel's terms](https://account.pa.casino.fanduel.com/terms) and
[house rules](https://www.fanduel.com/fanduel-sportsbook-house-rules-pa), and
[DraftKings' terms](https://sportsbook.draftkings.com/legal/pa-terms-of-use). That meets the
condition for building hedge suggestions in Phase 5. This file records the owner's
conclusion and does not quote the Pennsylvania text.

What could be read comes from related documents, not the Pennsylvania text:

- `fanduel.com/terms`, which the first draft cited, is FanDuel's fantasy terms, updated
  2026-12-02. It prohibits using "any robot, spider, scraper, sniping software or other
  automated means to access the Service".
- FanDuel's sportsbook terms for Louisiana, dated 2026-03-30, require every bet to be placed
  through its own interfaces and prohibit bots, letting anyone else use the account and
  holding more than one account.
- The house rules that each book filed with the Massachusetts regulator prohibit betting as
  an agent or proxy for someone else. DraftKings' rules void "Syndicate Betting", defined as
  customers working together to place bets.
- Read again on 2026-12-27 for same-game parlays, the same two house rules say that a void leg
  comes out of one, which is priced again on the legs left and stands. Neither names SGP+ or
  SGPx or says how a promotion counts its legs ("SGP+ and SGPx" in Phase 5).
- None of these documents mentions hedging or arbitrage by name. FanDuel's house rules
  acknowledge "related or corresponding bets" on "the betting products of other third
  parties" and accept no liability when one side is voided.
- Both books keep wide discretion. FanDuel may exclude a customer from promotions "without
  any requirement to give reasons". Search results quote DraftKings' terms as prohibiting
  "Any type of bonus abuse", without a definition.

Nothing read contradicts the rules under "Legal and compliance". The terms of each promotion
were not reviewed, and they can add conditions of their own.

**BetMGM.** Its [Pennsylvania terms](https://help.pa.betmgm.com/en/general-information/legal-matters/general-terms-and-conditions),
dated 2026-10-06, were read by Claude through a page reader on 2027-01-01, for
[#519](https://github.com/JustinGOrefice/SportsTools/issues/519). The owner then read them, and
chose the same day to go on with BetMGM:

- **Hedging.** Section 9.2 counts as bonus abuse "zero risk bets, wagering on both sides of an
  event, or hedge betting in relation to bonus funds", for which BetMGM may void the bets and
  keep the winnings. It does not say whether the other side has to be at BetMGM. So the tool
  works out no hedge for a BetMGM promotion, and sends no other book's hedge there.
- **Both sides of a game.** Section 14.1 prohibits "betting on all possible outcomes of a game or
  event". The promotions report warns when two BetMGM promotions have plays on both sides of a
  game. Nothing warns of the other ways it can come about: a BetMGM promotion's play against a
  smart bet at BetMGM or a bet in the log, or against a play, a hedge or a smart bet at another
  book.
- **Tools and AI.** The Unfair Advantage Policy, on the same page, says that "All player actions
  taken on the BetMGM platform must be player-generated without AI assistance", and prohibits
  "Any tool that makes decisions for, or advises decisions to, a player". It makes no exception
  for a tool that the player wrote. It sits beside poker rules and points to a Poker FAQ, so it
  reads as meant for poker, but it does not say that it is. Section 34.3, among the terms for
  poker and casino games, bars software that gives an unfair advantage over "other players".
  The policy's penalties go as far as closing the account and keeping its funds. This tool
  recommends bets, which the owner then places by hand. It uses no AI when it runs, and never
  connects to BetMGM. Nothing read says whether the policy covers such a tool.

**Fanatics.** Its [Pennsylvania terms](https://sportsbook.fanatics.com/legal/pa/terms-of-service),
dated 2025-06-09, and its [house rules](https://sportsbook.fanatics.com/legal/pa/house-rules),
dated 2026-08-31, were read by Claude through a page reader on 2027-01-01, for
[#519](https://github.com/JustinGOrefice/SportsTools/issues/519):

- **Tools.** They prohibit automated use, such as a "bot" that plays, and taking data from the
  platform by software for others or for commercial use. Nothing was found on AI, advice or
  comparing odds. This tool never connects to Fanatics: the owner types in each bet placed there,
  and each price there to be checked.
- **Hedging and promotions.** Hedging is not named. "Abuse of any offers, promotions, or Bonuses"
  is prohibited, is not defined, and is Fanatics' to judge. The tool values no Fanatics promotion
  and sends no hedge there.
- **Limits.** Fanatics may cut stakes without any breach of its terms.

### Pennsylvania's sports wagering regulations

Read on 2026-12-23 from the official Pennsylvania Code, which said that it took in changes
effective through 56 Pa.B. 6640 (October 3, 2026), for
[#11](https://github.com/JustinGOrefice/SportsTools/issues/11):

- **Betting for someone else.** The regulation prohibits it outright: "Wagering on the account
  of or on behalf of any other person, or any other form of proxy wagering"
  ([§ 1401a.7(a)(3)](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1401a/s1401a.7.html)).
  A book may not knowingly take such a bet, or allow "a person to make a wager utilizing the
  account of another person" (§ 1401a.7(b)(8) and (9)).
- **Letting anyone else use an account.** This reaches the owner through each book's terms,
  which must hold a "Prohibition from allowing any other person to access or use his or her
  sports wagering account"
  ([§ 1408a.4(b)(3)(i)](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1408a/s1408a.4.html)).
- **Where, and by what.** The same terms must prohibit betting "unless the player is
  physically located in this Commonwealth" (§ 1408a.4(b)(3)(ii)) and "utilizing automated
  computerized software or other equivalent mechanism to engage in sports wagering"
  (§ 1408a.4(b)(3)(v)).

Nothing in either section goes against the rules under "Legal and compliance". The site says
that its text may differ slightly from the printed code. Both sections are to be read again
with the other terms before each season.

### Google Play

Google Play's gambling policy matters only if a native app is built. It does not ban an app
that gives information and takes no bets. It treats "sports score/odds/performance tracking"
as companion functionality, so such an app may not carry gambling advertisements, and it may
not have buttons, links or web views that send the user to place a bet.

### Data for other sports and Early Win

These were read on 2026-12-21, eleven days after the rest of these findings, for same-game
parlays beyond the NFL ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188))
and Early Win ([#189](https://github.com/JustinGOrefice/SportsTools/issues/189)), which
FanDuel and DraftKings both run. The owner decided on them the same day. Nothing was signed
up for, no API was called and no data was downloaded.

#188 needs several past seasons of the NBA, college basketball and college football: each
game's result with its closing spread, total and moneyline, and players' box scores for the
props, so each link between legs can be fitted on some seasons and checked on others, as the
NFL's were. #189 needs each NBA game's score through the game and its pre-game win chance.
No source found is free, documented, openly licensed and complete. Every free source of NBA
box scores or play-by-play traces back to NBA.com, ESPN or Sports Reference, and no free
source with clear terms has several seasons of closing spreads and totals.

| Source | Free | Documented | What it gives | Terms | Decision |
|--------|------|------------|---------------|-------|----------|
| Bet Better's [Closing odds vs results across 14 sports leagues, 2021-2026](https://doi.org/10.17632/5mygfmbjsj.1), on Mendeley Data | Yes | The dataset page gives the method and the columns | For each NBA regular-season game from October 2021 to March 2026, the home team's closing win chance, with each book's margin removed and three books or more averaged, the result and the final score. Its college files each hold part of one season, too few. No spreads, totals, prices or players | CC BY 4.0: "Please credit Bet Better." Built from "Closing moneylines from The Odds API" | Accepted for the NBA's closing win chance and scores |
| [CollegeBasketballData.com](https://collegebasketballdata.com/terms) API | Yes: 1,000 calls a month, shared with CollegeFootballData | Yes | Men's college basketball results, player box scores, play-by-play with the score after each play, and lines from 2013: spread, total, moneylines and opening values | Commercial use and private storage allowed, kept after access ends. No bulk copies, mirrors or keys in public code | Accepted for college sides and totals, through its own API with the owner's own key |
| [CollegeFootballData.com](https://collegefootballdata.com/terms) API | Yes, within the same 1,000 calls | Yes | College football results, lines from 2013 by provider with a consensus, player box scores from 2004 and plays from 2001 | The same terms as CollegeBasketballData's | Accepted on the same conditions |
| [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md) release files built from ESPN | Yes | Yes, with data dictionaries | NBA results and player box scores from 1994, and play-by-play with the running score from 2002. Men's college basketball results from 2002, box scores from 2005 and play-by-play for 2003 and from 2006. College football results, box scores and play-by-play from 2004 | CC BY 4.0 for SportsDataverse's own work, not for betting lines or odds. ESPN's terms "apply separately" | Allowed, as nflverse's statistics are. Not its lines or odds, and not its files built from CollegeFootballData |
| [FiveThirtyEight's NBA Elo](https://github.com/fivethirtyeight/data/tree/master/nba-forecasts) | Yes | Its method was published. The file survives only in copies | A pre-game Elo win chance for each NBA game. The original ran to 2022-23, but the copies the research found end about 2020-21, apart from Paine's | CC BY 4.0. Its game information is from Basketball-Reference | Available, not decided |
| [Neil Paine's NBA Elo archive](https://github.com/Neil-Paine-1/NBA-elo) | Yes, to 2024-25. Later seasons are paid | A README only | FiveThirtyEight's series carried on to 2024-25, perhaps without that season's playoffs, by a method that may blend in betting prices | MIT for his own work. The rows carried over from FiveThirtyEight stay CC BY 4.0 | Available, not decided |
| [The Odds API's historical odds](https://the-odds-api.com/historical-odds-data/) | No: from $30 a month for 20,000 credits to $249 for 15 million | Yes | Spreads, totals and moneylines by book, FanDuel and DraftKings among them, in snapshots 10 minutes apart and 5 from September 2022: the NBA and college football from June 2020, college basketball from November 2020, props from May 2023. No results or box scores | Accepted under "Odds providers" | Parked with all paid data |
| [balldontlie](https://www.balldontlie.io/terms.html) | Games only. Box scores need $9.99 a month, play-by-play and odds $39.99 | Yes | NBA results and box scores. Play-by-play and odds only from 2025-26 | Any lawful use, wagering products and keeping the data included. Its sources are not named | Parked |
| [BigDataBall](https://www.bigdataball.com/tos/) | No: NBA play-by-play at $40 a season, odds or player data at $30 | Product pages | NBA play-by-play with the running score from 2002-03, and odds from 2020-21 | One copy, on one device, for personal, non-commercial use. It names FanDuel as its main source of odds, and no source for its play-by-play | Parked |

#### Bet Better's set

[The Odds API's terms](https://the-odds-api.com/terms-and-conditions.html), last updated
2026-08-31, say "Do not resell, repackage, or redistribute our data as a standalone data
product", whether through an API, a data feed, downloadable files "or any other format
intended to serve as a source of raw data for others". They allow "Calculating and
displaying values you derive from our data" and "Using our data in research papers and
analytical dashboards". The set holds no price and names no book, only each game's
margin-free win chance averaged across the books, so this roadmap reads it as values derived
from The Odds API's data, which its terms allow. The owner accepted that reading on
2026-12-21. Bet Better's
[NBA study page](https://betbetter.world/studies/nba-back-to-backs-2021-2026) says the prices
were "collected about 30 minutes before tip-off", with "Regular-season games only", so its
close is the price half an hour before tip-off, not the last one. Anything the tool shows
that is built on it credits "Bet Better (betbetter.world)" in plain text, as that page
words it, with a link to the dataset's DOI and its licence, as CC BY 4.0 asks. The page
also asks for a link to itself, which the tool leaves out: the site's footer links an
"Affiliate Disclosure" and a "Best Betting Sites" page. The file is kept on the owner's
machine or server and never committed.

#### CollegeBasketballData and CollegeFootballData

Rad Sports Analytics LLC runs both under one set of terms, effective 2026-08-12. "Commercial
use is permitted." A user may "privately cache, store, normalize, and retain API responses",
keep what was fetched in "a private historical corpus" after access ends, and "perform
historical analysis, backtesting, feature engineering, and model training". A user may not
"sell, sublicense, publish, or provide API Data as a standalone dataset or bulk download",
operate "a raw feed, public database mirror, proxy", or "expose, transfer, publish, or embed
an API key in public or client-side code", and "API keys are non-transferable and may be
used only by the individual or organization to whom they are issued". Betting analysis is
the user's own responsibility under the law.

The free tier is 1,000 calls a month for both sites together.
[CollegeFootballData's tier page](https://collegefootballdata.com/api-tiers) says "Every API
key and tier covers college football and college basketball, with one shared monthly call
limit", but the terms tie each key to "the Applicable Platform", which they define as "The
Rad Sports Analytics platform whose API you access", so whether one key serves both sites
is to be seen at sign-up. That tier page lists historical data and betting lines on the free
tier; [CollegeBasketballData's](https://collegebasketballdata.com/api-tiers) keeps back only
extras such as previews, the live scoreboard and past seasons' pregame features. The owner
accepted both on 2026-12-21 for college sides and totals, on these conditions:

- Each is read only through its own API, with the owner's own free key. Keys stay in `.env`
  on the server, never in the web app's bundle or the repository.
- Nothing fetched is committed.
- No copy of their data made by anyone else is used. cbbreadr, which republished
  CollegeBasketballData's data as release files, was "Taken down at the request of
  collegebasketballdata.com's owner" and archived on 2025-08-20. SportsDataverse's files
  built from CollegeFootballData are left out too.
- Their lines are not documented as closing lines.
  [CollegeBasketballData's coverage page](https://api.collegebasketballdata.com/data-availability)
  says the spread behind its records against the spread comes from the first of six
  providers that has one and "may differ from the opening or closing line".
  [CollegeFootballData's](https://api.collegefootballdata.com/data-availability) says only
  "Provider and field coverage varies by game." and never says closing. Its own JavaScript
  client, archived on 2026-09-30, described the lines call as "Closing betting lines" in one
  place and "Betting lines" in another, but no current page says so. The tool treats them as
  lines taken at an unknown time, and says so wherever it uses them.

This roadmap reads the terms as letting figures fitted on the data, such as the link
between two legs, be committed, as the NFL's are: they let a user "publish and commercialize
independently created analyses, models, model weights", while the API Data that may not be
published includes "stored or normalized copies". That reading is not part of the owner's
decision.

#### SportsDataverse

Its DATA-USE.md, which has no date, says "SportsDataverse licenses its own work in the data
under the Creative Commons Attribution 4.0 International license", that "League and team
names and logos, and betting lines or odds that appear in the data, aren't covered by it",
and that "Upstream provider terms apply separately": "the CC BY 4.0 grant doesn't override
their terms". Its NBA files name ESPN as their source.
[Disney's terms of use](https://disneytermsofuse.com/english/), last updated 2024-05-24,
cover products "branded Disney, ABC, ESPN". They forbid anyone to "access, monitor, copy or
extract the Disney Products using a robot, spider, script, or other automated means",
including for "compiling, building, creating or contributing to any collection of data, data
set or database", and they license use "for your personal, noncommercial use only".

The case for the files is the footing on which this roadmap uses nflverse's statistics: a
published, documented compilation under CC BY 4.0, downloaded from its releases. The roadmap
accepted nflverse's on that licence without examining where nflverse gets its data, and the
project itself never calls ESPN. The case against is recorded here as well. Disney's terms
forbid the scripted collection the files come from, SportsDataverse says ESPN's terms still
apply, and this roadmap set nflverse's FantasyPros rankings aside partly because the terms
of their source left their licence unclear (see "Projection sources"). The owner weighed
both on 2026-12-21 and allowed the files, on these conditions:

- They are downloaded from SportsDataverse's releases. ESPN's own APIs are never called.
- No betting line or odds in them is used. The licence leaves them out, and the NBA spreads
  of its 2024 to 2026 seasons are "the real consensus closing line" from "The Odds API
  historical backfill", as the commit that added them says. The script that built them reads
  a private copy of The Odds API's history, and The Odds API's terms do not allow its data
  to be passed on as files.
- None of SportsDataverse's files built from CollegeFootballData is used, since
  CollegeFootballData's terms forbid bulk copies.
- The files stay on the owner's machine or server. Anything shown from them credits "Data:
  SportsDataverse (sportsdataverse.org), CC BY 4.0", as DATA-USE.md asks.

Apart from those conditions, the research found games whose play-by-play ends on a score
other than the final, so each game's last play-by-play score is to be checked against its
final score before the game is used.

Measuring Early Win found one more thing on 2026-12-21. Since 2026-12-11 the NBA's
play-by-play release, `espn_nba_pbp`, places the plays within each second of the clock by
stats.nba.com's order and rebuilds the running score in that order: its `order_source` says
`v3_placement`, and it carries NBA.com's game and action numbers. That makes it partly
built on NBA.com, which is ruled out below. SportsDataverse kept a copy of the release
from before the change, `espn_nba_pbp_pre_order_2026-12`, built from ESPN alone, whose
running score is ESPN's or rebuilt from ESPN's own scoring plays in ESPN's order, and
`scripts/early_win.py` reads that. Its notes call it a copy for rolling back that no
loader reads, so it may not stay.

#### FiveThirtyEight and Neil Paine: not decided

FiveThirtyEight's data repository says "Unless otherwise noted, our data sets are available
under the Creative Commons Attribution 4.0 International License" and "As of June 13, 2023,
sports predictions and forecasts are no longer being updated." Its NBA page links the Elo
file only on FiveThirtyEight's own site, which now redirects elsewhere, so only copies of it
remain. The original ran to 2022-23, but the copies the research found end about 2020-21.
Only Paine's archive and an archived copy of the dead link go further, and neither was
checked for those seasons.

Neil Paine's "Archive of NBA Elo data (updated from FiveThirtyEight version)" is under the
MIT License, "Copyright (c) 2024 Neil Paine". That covers his own work: the rows carried
over from FiveThirtyEight stay under CC BY 4.0. The research found it runs to 2024-25, with
later seasons behind his paid newsletter, and that the file for 2025 may stop before that
season's playoffs. It also found that his later method may blend preseason win-total odds,
linked from Basketball-Reference, and FanDuel's market prices into the Elo, so those win
chances may be partly a betting market's. It did not check the file's columns.

FiveThirtyEight's README for its older NBA Elo file says "Game information is from
Basketball-Reference.com", so only the probability columns of either would be used, with
scores from a source accepted above. Of those, the Elo win chance would be used, not the
RAPTOR one, which the research found is built on the NBA's player-tracking data. Both are
recorded as available. The owner has not decided on them.

#### Paid data: parked

On 2026-12-21 the owner chose to wait on all paid data for #188 and #189 and take it up
later. What each would give:

- **The Odds API's historical odds**, the only documented source found of closing lines at
  the owner's own books, from 2020-21. It has no closing field, so a close is the last
  snapshot before a game starts. Its paid plans are $30 a month for 20,000 credits, $59 for
  100,000, $119 for 5 million and $249 for 15 million, and a historical call costs "10 per
  region per market". The research reckoned one month of the $119 plan covers spreads,
  totals and moneylines for all three sports from 2020-21 to 2025-26. The page says
  "coverage of US bookmakers was limited in 2020", which can be checked on the free plan
  first.
- **balldontlie**: NBA box scores at $9.99 a month, and play-by-play and odds at $39.99 a
  month but only from 2025-26, too few seasons. Its terms, last updated 2026-12-20, allow
  "any lawful personal or commercial purpose", including "lawful sportsbook and wagering
  products", and keeping the data after a subscription ends. But "Data is aggregated and
  compiled from multiple third-party sources, and we do not guarantee its origin", and the
  terms "cover only rights we can grant": if any of it comes from NBA.com, NBA.com's ban on
  gambling use still applies.
- **BigDataBall**: NBA play-by-play with the running score at $40 a season from 2002-03, and
  odds at $30 a season from 2020-21. Its terms, last updated 2024-07-03, allow exporting
  "only one copy" to an "only single device", "only for your personal, non-commercial use",
  so the files could live on the computer or on the server, not both, and not in the nightly
  backup. Its help pages name FanDuel for its odds: "Our main resource is FanDuel's
  sportsbook for most of the sports", in a reply of 2024-01-19. It names no source for its
  play-by-play. The research found it keyed to NBA.com's game ids, with a change of format
  in November 2025, about when NBA.com's statistics endpoints were reported to stop
  returning data. That points to NBA.com and its ban on gambling use, though only
  circumstantially.
- Others of the kind, such as SportsDataIO's Discovery Lab for personal use, publish neither
  their prices nor how many seasons they hold.

#### Ruled out for these needs

- **Anything built on NBA.com**, such as `nba_api` and most NBA sets on Kaggle.
  [NBA.com's terms](https://www.nba.com/termsofuse), last updated 2026-07-13, say its
  statistics "may not be used in connection with any gambling activity (including legal
  gambling activity)", and its endpoints are undocumented.
- **ESPN's APIs called directly**, as the ESPN functions of hoopR, cbbpy and cfbfastR do:
  undocumented, and Disney's terms forbid the scripted collection, as quoted above.
- **Sports Reference**: no API, and its
  [data-use page](https://www.sports-reference.com/data_use.html) says "you should not create
  websites or tools based on data you scrape from Sports Reference or any of our sites".
- **Sportsbook Reviews Online, and the odds archives built on it**: the research recorded
  that its terms forbid using its content without written consent. Its terms page could not
  be opened again on 2026-12-21.
- **Kalshi**: its
  [Developer Agreement](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf),
  v1.1, says "Use of Kalshi APIs is expressly limited to facilitating a members own trading
  on the Exchange", forbids storing the data for anything else, and requires membership.
- **Polymarket**: under its [terms](https://polymarket.com/tos), effective 2026-08-11, no
  one in the United States may trade on it, a person in a restricted jurisdiction is "only
  permitted to use the Content Features on the Site", and no one may "Use any data mining
  tools, robots, crawlers, or similar data gathering and extraction tools to scrape".
- **Sportradar's trial**: "for internal testing and evaluation purposes only", with no
  "gambling or betting-related purposes without express written approval", and the data
  destroyed when it ends ([terms](https://developer.sportradar.com/terms-and-conditions),
  last updated 2026-11-13).
- **SportsDataIO's trial**: scrambled data, and production access "only available as part of
  a commercial licensing discussion".
- **TheRundown**: its free and Starter tiers may store data "for no more than 24 hours".
  Only its Ultra plan and above may keep data, and only while subscribed
  ([terms](https://therundown.io/terms-and-privacy), last updated 2026-12-14).
- **SportsGameOdds**: past odds only on its paid plans, and "Within 30 days, you agree to
  permanently delete or destroy all Data obtained from the Service" once an account ends
  ([terms](https://sportsgameodds.com/terms), last updated 2026-06-23).

#### Leads only a person in a browser can check

Both sites refuse automated readers, and both refused again on 2026-12-21.

- AusSportsBetting is said to offer free downloads of past NBA odds. Neither the files nor
  their terms could be read.
- NatStat: the research recorded a price of $8.49 a month, from NatStat's own post of May
  2024, and read a copy of its documentation, which grants an explicit commercial licence to
  the data a customer retrieves and lists results, box scores, play-by-play, win chances and
  lines. It does not name its sources, how far back its lines go or whether they are closing
  lines: those are to ask NatStat in writing.

#### Pennsylvania and college player props

Read from the Gaming Control Board's own records on 2026-12-22: Pennsylvania's licensed
sportsbooks may not offer player props on college athletes, so the tool lists none, and
#188's college parlays in Pennsylvania are sides and totals only. `pa-markets.toml` lists
no college player props, and the college box scores are not needed.

No statute or regulation names the rule. A book may offer only the events and wager types
the Board approves in its Catalog of Events and Wagers (58 Pa. Code § 1401a.6(a) and
§ 1408a.3(i)–(j)), and may not knowingly accept "any wagers other than those permitted by
the Board" (§ 1401a.7(b)(6)). The Board has not approved college player props. On 2024-03-20
it fined a licensee $10,000 "for offering unapproved college prop bets" from 2022-08-27 to
2022-09-11, and at that meeting the platform operator's counsel told the Board that "college
prop bets are not permitted in Pennsylvania, they cannot be accepted." Betting on college
games is allowed (§ 1401a.6(b)(2)), and fantasy contests on college players are barred by
statute (4 Pa.C.S. § 326(a)(2)), so a contest is no way around it. The record leaves college
team props unclear: they stay out unless the owner decides otherwise.

The approved catalogs are not published, so the Board could change this without a
rulemaking, and the latest record that says so is from 2024. No Board press release, change
to the Pennsylvania Code or Bulletin notice changed it through 2026-12-19. A college player
prop seen at a Pennsylvania book is taken as the book's error, as in 2022, not as
permission, and a book's own list of what it offers in Pennsylvania is a prompt to read the
Board's records again, not the authority. These sources are re-read each August, before the
college football season, with the yearly re-read ("Legal and compliance"):

- [58 Pa. Code § 1401a.6](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1401a/s1401a.6.html),
  [§ 1401a.7](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1401a/s1401a.7.html)
  and [§ 1408a.3](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1408a/s1408a.3.html)
- The Board's [press release of 2024-03-20](https://gamingcontrolboard.pa.gov/sites/default/files/2024-03/032024_Fines_0.pdf),
  the [transcript of that meeting](https://gamingcontrolboard.pa.gov/sites/default/files/2024-10/03.20.2024_FINAL%20MEETING%20TRANSCRIPT.pdf),
  pages 57 to 62, and its [press releases](https://gamingcontrolboard.pa.gov/news-and-transparency/press-release)
  since

#### What this leaves

From the sources accepted or allowed, without paid data:

- Early Win (#189) was measured on the NBA's regular seasons from 2021-22 to mid-March
  2026, with the score through each game from SportsDataverse and the pre-game win chance
  from Bet Better's set, and built on 2026-12-22: see its entry under Phase 5.
- College sides and totals (#188) can be measured on CollegeBasketballData's and
  CollegeFootballData's results and lines, as lines taken at an unknown time. They were on
  2026-12-22: Phase 5 has the figures. The owner said yes that day to measuring them again
  on closing lines once a documented source of them is allowed, which waits with the paid
  data.
- NBA same-game parlays (#188) have box scores from SportsDataverse but no documented
  closing spreads and totals, which wait for the paid data. On 2026-12-23 the moneyline, the
  spread and the total were measured without them, from Bet Better's win chances and a
  typical total: Phase 5 has the figures and why the method is weaker. Player props were not.

## Decisions

Settled by the owner on 2026-12-10:

| Decision | Choice |
|----------|--------|
| Audience | A personal tool for the owner |
| State | Pennsylvania |
| Paid services | Free tiers first, upgrading later |
| Front end | React and TypeScript |
| How to read Sleeper's terms | Sleeper's documentation permits non-commercial use of the documented endpoints |
| Projection source | A baseline built from nflverse results in Phase 2. The FantasyPros API is the backup, if its cost and its clause on competing products are acceptable |
| Odds provider | The Odds API on its free plan of 500 credits a month, with SportsGameOdds as the backup. The owner has created the API key |

"Phase 0 findings" has the reasons for the last three.

Settled by the owner on 2026-12-20 and 2026-12-21:

| Decision | Choice |
|----------|--------|
| Hosting | NoNews's server, behind client certificates, deployed on 2026-12-20 ([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)) |
| Bet Better's NBA set | Accepted for the NBA's closing win chance and scores |
| CollegeBasketballData and CollegeFootballData | Accepted for college sides and totals, each through its own API with the owner's own key, with nothing fetched committed and no copy made by anyone else |
| SportsDataverse's files built from ESPN | Allowed, as nflverse's statistics are. Not their betting lines or odds, and not the files built from CollegeFootballData |
| Paid data for [#188](https://github.com/JustinGOrefice/SportsTools/issues/188) and [#189](https://github.com/JustinGOrefice/SportsTools/issues/189) | Parked, to be taken up later |

Phase 4 has the reasons for the first, and "Data for other sports and Early Win" under
"Phase 0 findings" for the rest.

Settled by the owner on 2026-12-23:

| Decision | Choice |
|----------|--------|
| The first score is in and the new season has no statistics ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | Last season's games stand in, with a note, rather than an error |
| Where a dynasty player's later seasons start from ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)) | The usage model's rate, as before |
| A dynasty player with no NFL team between seasons ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | Keeps his rate, with a note that he is unsigned |
| NBA same-game parlays without past lines ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)) | Measured with the free data already approved, as the owner said yes to, told that it is weaker than closing lines. Using Bet Better's win chances, the spread worked out from them and the typical total were Claude's choices in building it |
| An NBA spread with the total ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)) | Only the favourite's with the over or the underdog's with the under, as in the college bands that lean |
| Two kinds of college parlay that were left out ([#188](https://github.com/JustinGOrefice/SportsTools/issues/188)) | Fixed to focus on the best parlay: football's favourite winning by less than the points, and basketball's moneyline with the total from 10 to 15 points |
| Logging a recommended bet ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)) | A Log this bet button under each recommended promotion. The hedge's button and the odds and stake left to change were Claude's choice in building it |
| What a bonus bet counts at ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)) | 70% of its face value, until the owner says that enough bonus bets are logged |
| Bonus bets in the average edge against the closing line ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)) | Left out, and the report says how many |
| Bringing the player list's daily fetch back to 11:40 AM ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)) | One wait longer than 24 hours, on a Tuesday or a Wednesday |
| Two fields that Sleeper's documentation does not show, `co_owners` and `draft_rounds` | Both kept: they come from endpoints it documents |
| Week-1 biases of players who have a projection ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | A week-1 adjustment for players on a new team, tight ends and running backs, measured after #75's lines, fitted on some seasons and tested on the others, and used only if it does better on the seasons it was not fitted on; otherwise what is found is reported and nothing changes. The lines are now shelved, and Claude took it as no longer waiting for them |

Phase 2 has the first, "Player values" the next two, Phase 5 the same-game parlays', Phase 4
the button and the player list's fetch, Phase 6 the bonus bets', Phase 3 and "Player values"
the two Sleeper fields, and "Open issues" the week-1 adjustment.

Settled by the owner on 2026-12-24:

| Decision | Choice |
|----------|--------|
| A paid plan of The Odds API for week 1's betting lines ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | None, so the lines are shelved and none of them is merged. The owner was told that a working version needs a check on past player props, which only paid plans have, from May 2023, at about 60,000 credits for every week of 2023 to 2025 on the 100K plan, $59 for one month, and reads in week 1 again after the injury news, on the 20K plan at $30 a month, and that the free plan's 500 credits a month cannot give either. The plan the owner said yes to on 2026-12-23, player props in week 1 only for players with no projection, read once and each labelled as from betting lines and not checked on past seasons, is shelved with them. Week 1's projections rest on last season's games, with a note |
| Waivers once a dynasty league's championship is over ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | Sleeper's rules for the offseason: once the championship is over, moves are closed until the renewed league opens them, and once it allows moves, before its draft if it allows that and otherwise after it, stashes are listed there, counting only later seasons until week 1. This replaced the stashes for later seasons that #241 listed once a dynasty league's playoffs were over (#285) |
| Fitting the usage model's settings again | With a script kept in the repository, fitted on 2013 to 2019 and tested on 2020 to 2026, changing a setting only if it does better on the seasons it was not fitted on. It was to follow #75's lines; with them shelved, Claude took it as no longer waiting for them |
| A spread setting of its own for a full point a catch | A separate setting for full-point scoring. Claude had recommended keeping one setting for every scoring |
| A dynasty league's values after its last week ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)) | Kept as they are: a league whose last week is 16 or earlier goes on moving later-season values as the NFL's weeks to 17 count, then holds from week 18, and one that ends in week 17 already holds. Claude had recommended keeping them, against holding them from the week after the league's last |
| Week 18 ([#75](https://github.com/JustinGOrefice/SportsTools/issues/75)) | "Week 18 generally never counts", in the owner's words. Claude told the owner the same day, without asking, that a league without playoffs and the reviews still counted it, and fixed both on 2026-12-25: such a league takes week 17 as its last, and no review grades a week after a league's last. How was Claude's choice |
| Grading a finished week | Wait for every final game's statistics: look again every 5 minutes once nflreadpy's copy of a day is past, grade anyway after 3 days naming the game left out, and never say a player did not play when Sleeper gave him points. Claude recommended it; the 3 days are Claude's. Built in #342 (Phase 2) |

Phase 2 has what week 1's projections rest on, Phase 4 the waivers in week 18 that the second
replaces and the fix for week 18, and Phase 7 the usage model's settings and its spreads. The
[Fantasy Football guide's "Between seasons" section](wiki/Fantasy-Football.md#between-seasons)
describes the dynasty values after a league's last week. "Open issues" lists the refit as left,
under #75.

Settled by the owner on 2026-12-26:

| Decision | Choice |
|----------|--------|
| What the draft assistant covers ([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)) | Snake and linear drafts, full and dynasty rookie ones, as a command and as a web page, with rookies who have yet to play given a value. "Other features worth building" has the rest |
| Tackles on kicks and punts ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)) | Left in the tackles of team defences and individual defenders, as nflverse counts them |
| A week whose snap counts are not out yet ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)) | Counts the defenders who have statistics |
| A job that refreshes the projections ([#6](https://github.com/JustinGOrefice/SportsTools/issues/6)) | Not needed |
| A weekly brief written with the Claude API ([#10](https://github.com/JustinGOrefice/SportsTools/issues/10)) | Not needed: the weekly digest covers it |
| The margin on what bonus bets are worth ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)) | One standard error, on settled bets only. How narrow it has to be was settled on 2026-12-28, below |
| Where the yearly re-read is tracked ([#11](https://github.com/JustinGOrefice/SportsTools/issues/11)) | In this file, under "Legal and compliance" |

Settled by the owner on 2026-12-27:

| Decision | Choice |
|----------|--------|
| Whether to go on reading Sleeper's documented API before Sleeper has answered in writing ([#11](https://github.com/JustinGOrefice/SportsTools/issues/11)) | Yes, within the rules in "Legal and compliance". "Read again on 2026-12-27" has why it is asked |
| Which seasons the share of a player on reserve goes by, on the draft board ([#345](https://github.com/JustinGOrefice/SportsTools/issues/345)) | 2021 to 2025, which give 29%. All ten from 2016 on gave 23% |
| What ranks the players on the draft board before a season ([#331](https://github.com/JustinGOrefice/SportsTools/issues/331)) | The forecast in `draft/forecast.py`, for rookies and veterans, on the draft board only. The values and the trade analyzer keep their figures. "Player values" has what it rests on |
| Whether a kicker's later seasons count how far he may end from his expected rate, as other players' do ([#1](https://github.com/JustinGOrefice/SportsTools/issues/1)) | Yes, by how far kickers' projections moved in past seasons and not their scores, chosen on 2026-12-28. Phase 7, "Kickers", has the figures |
| How hard a kicker's projection is pulled towards the average kicker's ([#349](https://github.com/JustinGOrefice/SportsTools/issues/349)) | By 12 games, where it was 1, and the draft board keeps his whole difference, where it kept a quarter. Phase 7, "Kickers", has the figures |

Settled by the owner on 2026-12-28:

| Decision | Choice |
|----------|--------|
| How many bonus bets are enough to replace the 70% ([#83](https://github.com/JustinGOrefice/SportsTools/issues/83)) | At least 20 settled ones that have a worth at the close, with a margin on it of 5 points of face value or less. Claude recommended both numbers |

Settled by the owner on 2026-12-31:

| Decision | Choice |
|----------|--------|
| How often an alternate spread pushes ([#368](https://github.com/JustinGOrefice/SportsTools/issues/368)) | By the game's own spread, in the promotions and the smart bets, and not only by the line's number, as Claude recommended. How is Claude's choice, and "How often a spread or a total pushes" in Phase 5 has it with the check on past seasons |
| What a push leaves of each promotion ([#368](https://github.com/JustinGOrefice/SportsTools/issues/368)) | As the table of promotions in Phase 5 has it, as Claude proposed |
| Whether a player listed Out or Doubtful goes to an open reserve spot before a drop is named ([#367](https://github.com/JustinGOrefice/SportsTools/issues/367)) | Yes, like one on injured reserve, where the league's settings let him: no drop is named. The owner chose this over Claude's recommendation, to mention the spot and still name and count the drop, knowing that the spot is gone by the team's next game for 50% of those listed Out and 66% of those listed Doubtful, against none on injured reserve, so that many pickups look better than they are |
| Whether suspended, holdout and NA players do too ([#367](https://github.com/JustinGOrefice/SportsTools/issues/367)) | Yes, by the same rule, as Claude proposed. How long their spots last was not measured. When a one-week tag counts, who moves first and what a locked bench or roster does are Claude's choices, for them all (Phase 3) |
| Which games of the playoffs count ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)) | First, second and third place alone, in every league, since those are paid and "otherwise they dont matter". A bye, a game for a lower place and one in the bracket of the teams that missed the playoffs count nothing. A dynasty league's pickups for later seasons stay |
| How a playoff week still ahead counts ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)) | In full while the team can still play for a place that counts, as Claude recommended, and not at the chance that it is still playing then |
| Whether a player listed Out or Doubtful makes room on a playoff bye ([#410](https://github.com/JustinGOrefice/SportsTools/issues/410)) | No, unless his tag still holds in the first week after it that counts, as Claude proposed |
| Whether that holds in `waivers` alone ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)) | No, in `values` and `trade` as well, where Claude had recommended `waivers` alone |
| Whether a regular-season game counts once a team can no longer make the playoffs ([#366](https://github.com/JustinGOrefice/SportsTools/issues/366)) | No, as Claude recommended: "stop counting them once we're out", which is only once it is out on wins, never because it looks unlikely. How that is told, and what a team that is out is shown, are Claude's choices (Phase 3) |
| Whether a backup or a watch that is overdue also sends a notification ([#369](https://github.com/JustinGOrefice/SportsTools/issues/369)) | Yes, to the phone. Which watch sends it, when, and what counts as overdue are Claude's choices ("Whether the backups and the watches still run" in Phase 4) |
| Whether the Settings page marks the lineup alerts and the weekly digest while every device's push service refuses their notifications | Yes, as Claude recommended. How it is done is Claude's choice ("Whether the backups and the watches still run" in Phase 4) |
| Whether the Settings page flags them too when the last phone was dropped, and says how to turn it back on | Yes, as Claude recommended, as a pull request of its own. Turning notifications off yourself does not flag them. How it is done, and what makes the buttons work on a phone that was dropped, are Claude's choices (the same part of Phase 4) |
| How the weekly digest's notification fits on a phone ([#388](https://github.com/JustinGOrefice/SportsTools/issues/388)) | One short line for each league, none for a league with nothing left to decide, and a tap that opens the whole digest in the app, as Claude recommended, as a pull request of its own. What each line says, when a league has nothing left to decide and how the page works are Claude's choices (after "The weekly digest followed" in Phase 4) |

| Where a player's chance of leading a King of the Court night comes from ([#190](https://github.com/JustinGOrefice/SportsTools/issues/190)) | The night's points, rebounds and assists lines, at a credit a game, and not box scores alone, as Claude recommended |
| What a share of its pool is worth ([#190](https://github.com/JustinGOrefice/SportsTools/issues/190)) | The pool over the people taken to have backed that player: 80,000 entered, each player backed as often as he leads, and players under a 2.5% chance left out, as Claude recommended ("King of the Court" in Phase 5) |

Settled by the owner on 2027-01-01:

| Decision | Choice |
|----------|--------|
| Whether to go on using nflverse's snap counts, which come from Pro Football Reference ([#370](https://github.com/JustinGOrefice/SportsTools/issues/370)) | Yes, on nflverse's licence, and not ask nflverse or Sports Reference first, or stop using them. "Projection sources" has what the terms say and what stays unanswered |
| Whether a player listed Out or Doubtful this week counts as out in the lineups of later weeks ([#436](https://github.com/JustinGOrefice/SportsTools/issues/436)) | No, he counts from the next week, as in the projections, the values and the waiver targets, and as Claude recommended, knowing that the chances then run a little high when he misses more than one week. One on injured reserve still counts as out |

Settled by the owner on 2027-01-02:

| Decision | Choice |
|----------|--------|
| Whether the draft board goes on using its preseason forecast, in a league that drafts after the season's first game, for rookies and for veterans who missed the season before ([#612](https://github.com/JustinGOrefice/SportsTools/issues/612)) | Yes. Until when, and how the forecast is put on the scale of the values, are Claude's choices, and "Player values" has them |

Still open:

| Decision | Recommendation |
|----------|----------------|
| Web app or native apps | PWA first; wrap it for the stores later if needed |
| FiveThirtyEight's and Neil Paine's NBA Elo | Recorded as available, not decided ("FiveThirtyEight and Neil Paine: not decided") |

"What's next" lists the decisions that open issues wait for.

When to move a service off its free tier:

| Service | Upgrade when |
|---------|--------------|
| Odds data | Prop lines are needed every day as projection input, the Phase 6 bet list needs fresher prices than on-demand fetching gives, or closing-line value needs historical odds |
| Projections | The baseline built from nflverse results proves too weak in the Phase 7 backtest, or its data breaks during a season |
| Hosting | Done: the app moved to NoNews's server on 2026-12-20 ([#172](https://github.com/JustinGOrefice/SportsTools/issues/172)) |

## Risks

| Risk | Mitigation |
|------|------------|
| A law, a tax rule or a provider's terms change | Re-read them every year before the season, as "The yearly re-read" under "Legal and compliance" tracks |
| A data source changes or disappears | Adapters, synthetic fixtures and a second source identified in Phase 0 |
| Sleeper treats its Terms of Use as covering the API | Ask Sleeper for its written answer. Until then call only documented endpoints, stay non-commercial and far below the rate limit, and stop if Sleeper objects ("Read again on 2026-12-27") |
| The baseline projection is weaker than a professional one | Measure them in the Phase 7 backtest, say in the reports what it checks and what it does not, and keep the FantasyPros API as the backup |
| A free odds quota is too small for a feature's refresh rate | Fetch on demand, cache, show each price's age, and upgrade at the points listed under "Decisions" |
| Confidence figures look precise but are miscalibrated | Measure their calibration in the Phase 7 backtest, say in each report what it checks and what it does not, and run it again as seasons are added |
| Sportsbooks limit accounts that mostly play promotions | Show unhedged options and leave the choice to the owner |
| Store review rejects or restricts the app | The PWA needs no review; treat native as optional |
| The fantasy season ends before the engine has been run on the owner's leagues | It was built in time for the 2026 playoffs. Failing that, check it against 2026 data in the offseason, as the backtest and the performance review already do, and target the 2027 draft |

## Sources

- [Sleeper API documentation](https://docs.sleeper.com/)
- [Sleeper General Terms of Use](https://support.sleeper.com/en/articles/5486620-general-terms-of-use)
- The Internet Archive's copies of Sleeper's terms of
  [2026-07-14](https://web.archive.org/web/20260724043901/https://support.sleeper.com/en/articles/5486620-general-terms-of-use),
  [2026-07-24](https://web.archive.org/web/20260817224635/https://support.sleeper.com/en/articles/5486620-general-terms-of-use) and
  [2026-11-17](https://web.archive.org/web/20261122005519/https://support.sleeper.com/en/articles/5486620-general-terms-of-use)
- The changes to Sleeper's API documentation of
  [2026-08-11](https://github.com/blitzstudios/slate/commit/4168cf4) and
  [2026-10-21](https://github.com/blitzstudios/slate/commit/bbd724c), and
  [one project's notes](https://github.com/Prometheus-Frameworks/TIBER-Ops/issues/37) on asking
  Sleeper
- MyFantasyLeague's [API page](https://api.myfantasyleague.com/2026/api_info),
  [terms](https://home.myfantasyleague.com/terms.html) and
  [prices](https://home.myfantasyleague.com/), nflverse's
  [build times](https://status.nflverse.com/), Fleaflicker's
  [API documentation](https://www.fleaflicker.com/api-docs/index.html) and
  [terms](https://www.fleaflicker.com/terms),
  [Disney's terms](https://disneytermsofuse.com/english/) for ESPN, and
  [Yahoo's fantasy football terms](https://legal.yahoo.com/us/en/yahoo/terms/product-atos/fantasy-football/general/index.html)
- [Pennsylvania Gaming Control Board guidance on proxy wagering](https://gamingcontrolboard.pa.gov/sites/default/files/2026-09/PGCB%20Ltr%20to%20iGaming%20and%20Sports%20Wagering%20Holders-Operators%20RE%20Guidance%20on%20Monitoring%20Accounts%20for%20Proxy%20Wagering%20-%2010.3.2023.pdf)
- 58 Pa. Code [§ 1401a.7](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1401a/s1401a.7.html)
  and [§ 1408a.4](https://www.pacodeandbulletin.gov/Display/pacode?file=/secure/pacode/data/058/chapter1408a/s1408a.4.html),
  from the official Pennsylvania Code
- [The Gaming Control Board's sports wagering regulations](https://pgcb.pa.gov/files/legislation/125-220_temp_Sports_Wagering.pdf),
  whose § 1401.6, now 58 Pa. Code § 1401a.6, names the wagers the Board may approve, and
  its [list of sportsbooks](https://gamingcontrolboard.pa.gov/sites/default/files/licensure/Expanded%20Gaming%20Information%20and%20Links/Sportsbook_Master_List.pdf),
  updated 2024-12-20
- [Pennsylvania Department of Revenue on gambling and lottery winnings](https://www.pa.gov/agencies/revenue/forms-and-publications/pa-personal-income-tax-guide/gambling-and-lottery-winnings)
- [Kiplinger on the federal limit on gambling loss deductions](https://www.kiplinger.com/taxes/new-gambling-loss-deduction-limit)
- [IRS Topic 419, gambling income and losses](https://www.irs.gov/taxtopics/tc419) and
  [IRS Publication 529](https://www.irs.gov/pub/irs-pdf/p529.pdf), for the records a
  deduction of losses needs
- [Pennsylvania Gaming Control Board help for problem gambling](https://responsibleplay.pa.gov/get-gambling-addiction-help/)
- [DraftKings Sportsbook terms of use](https://sportsbook.draftkings.com/legal/us-terms-of-use)
  and its [Pennsylvania terms](https://sportsbook.draftkings.com/legal/pa-terms-of-use),
  which the owner read
- [DraftKings house rules filed in Massachusetts](https://massgaming.com/wp-content/uploads/DraftKings-House-Rules-8.18.25.pdf)
- [FanDuel fantasy terms of use](https://fanduel.com/terms)
- [FanDuel Sportsbook terms for Pennsylvania](https://account.pa.casino.fanduel.com/terms) and
  [house rules for Pennsylvania](https://www.fanduel.com/fanduel-sportsbook-house-rules-pa),
  which the owner read
- [FanDuel Sportsbook terms for Louisiana](https://d38ayms4az88sz.cloudfront.net/SB/LA/2026-03-30T12-57-08.html)
- [FanDuel house rules filed in Massachusetts](https://massgaming.com/wp-content/uploads/FanDuel-House-Rules-7.30.26.pdf)
- [Google Play policy on real-money gambling, games and contests](https://support.google.com/googleplay/android-developer/answer/9877032)
- [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
- [Apple developer forum report on gambling-related content](https://developer.apple.com/forums/thread/836211)
- [Legal Sports Report on Pennsylvania sports betting](https://www.legalsportsreport.com/sports-betting-states/pennsylvania/)
- [nflreadpy](https://pypi.org/project/nflreadpy/), the Python package for nflverse data,
  and the [nflverse data licence](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md)
- [DynastyProcess data](https://github.com/dynastyprocess/data), the source of the player id
  table, and its [licence](https://github.com/dynastyprocess/data/blob/master/LICENSE)
- [FantasyPros API terms of use](https://api.fantasypros.com/public/v2/terms-of-use),
  its [API overview](https://www.fantasypros.com/api-data/) and its
  [site terms](https://www.fantasypros.com/about/legal/)
- [ffopportunity](https://ffopportunity.ffverse.com/)
- [The Odds API](https://the-odds-api.com/), its
  [usage guide](https://the-odds-api.com/liveapi/guides/v4/),
  [bookmaker list](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html),
  [market list](https://the-odds-api.com/sports-odds-data/betting-markets.html) and
  [terms](https://the-odds-api.com/terms-and-conditions.html), and a
  [third-party pricing comparison](https://oddspapi.io/blog/odds-api-pricing-2026-comparison/)
- [SportsGameOdds pricing](https://sportsgameodds.com/pricing),
  [TheRundown pricing](https://therundown.io/pricing) and [OddsPapi](https://oddspapi.io/)
- Sleeper's help pages
  [How do FAAB and waivers work?](https://support.sleeper.com/en/articles/4678615-how-do-faab-and-waivers-work),
  from its fantasy basketball help, and
  [Why was my waiver claim invalid?](https://support.sleeper.com/en/articles/3978623-why-was-my-waiver-claim-invalid),
  read on 2026-12-21, and
  [How does FAAB bidding work?](https://support.sleeper.com/en/articles/1876040-how-does-faab-bidding-work),
  from its fantasy football help, read on 2026-12-24
- Sleeper's help pages
  [Waivers for the Offseason](https://support.sleeper.com/en/articles/3978678-waivers-for-the-offseason),
  [How do I change the draft date/time?](https://support.sleeper.com/en/articles/3204540-how-do-i-change-the-draft-date-time),
  [How do I set a keeper deadline date?](https://support.sleeper.com/en/articles/4031926-how-do-i-set-a-keeper-deadline-date),
  [Can I set pre-draft rankings?](https://support.sleeper.com/en/articles/4268342-can-i-set-pre-draft-rankings),
  and [Can I trade during a draft?](https://support.sleeper.com/en/articles/4027030-can-i-trade-during-a-draft),
  read on 2026-12-25 for [#293](https://github.com/JustinGOrefice/SportsTools/issues/293)
- The Odds API's [outrights release notes](https://the-odds-api.com/releases/outrights.html)

Data for other sports and Early Win, read on 2026-12-21:

- Bet Better's [Closing odds vs results across 14 sports leagues, 2021-2026](https://doi.org/10.17632/5mygfmbjsj.1),
  on Mendeley Data
- CollegeBasketballData's [terms](https://collegebasketballdata.com/terms),
  [API tiers](https://collegebasketballdata.com/api-tiers) and
  [data availability](https://api.collegebasketballdata.com/data-availability)
- CollegeFootballData's [terms](https://collegefootballdata.com/terms),
  [API tiers](https://collegefootballdata.com/api-tiers) and
  [data availability](https://api.collegefootballdata.com/data-availability)
- [SportsDataverse's DATA-USE.md](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md)
  and [Disney's terms of use](https://disneytermsofuse.com/english/)
- [FiveThirtyEight's NBA forecasts data](https://github.com/fivethirtyeight/data/tree/master/nba-forecasts)
  and [Neil Paine's NBA Elo archive](https://github.com/Neil-Paine-1/NBA-elo)
- [The Odds API's historical odds data](https://the-odds-api.com/historical-odds-data/)
- [balldontlie terms](https://www.balldontlie.io/terms.html) and
  [BigDataBall terms](https://www.bigdataball.com/tos/)
- [NBA.com terms of use](https://www.nba.com/termsofuse) and
  [Sports Reference's data use page](https://www.sports-reference.com/data_use.html)
- [Kalshi's Developer Agreement](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf)
  and [Polymarket's terms](https://polymarket.com/tos)
- [Sportradar's terms](https://developer.sportradar.com/terms-and-conditions),
  [TheRundown's terms](https://therundown.io/terms-and-privacy) and
  [SportsGameOdds' terms](https://sportsgameodds.com/terms)
