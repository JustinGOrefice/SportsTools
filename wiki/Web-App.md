# Web App

The web app presents the same reports as the command line. It can run on your computer or be hosted for your own devices.

## Run locally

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
  league, shows only why. A [guillotine league](Fantasy-Football#guillotine-leagues) shows no record beside
  your team, here or on any other page.
- **Alerts.** What `alerts` prints: in each league, every slot in the lineup as set that
  will not score or may not, with the bench players who could take it. An empty slot or a
  starter who is out is marked apart from a questionable one. Each league's name leads to
  its lineup.
- **Weekly digest.** What `digest` prints: each league's week in a few sentences, under a link
  to the league. A tap on the digest's [notification](Fantasy-Football#what-the-notification-says),
  which says the same in fewer words, opens it, and the Leagues page links to it. It is worked
  out when the page is opened, always for this week, so its figures may be newer than the
  notification's, and it says when that was. When there is no digest it says why. It takes
  about as long to open as every league's Matchup and Playoffs tabs together.
- **Exposure.** What `exposure` prints: each game still to finish with your starters,
  your opponents' starters and your open bets on it, the players in more than one lineup
  or bet, and the bets on no one game. Its notes name a league's Lineup and Matchup tabs
  where the command line names `start-sit` and `matchups`, and the Bets page's forms for
  naming a prop's player, which are there until its game kicks off.
- **Draft.** What `draft` prints: in each league, every snake or linear draft that is not over,
  with whose pick it is, your next one, the latest picks, the best players still there and your
  picks so far, or why none is followed. The card with whose pick it is is marked while you are
  on the clock. The page reads each draft again every 30 seconds while it is on your screen,
  and at once when you come back to it, until every draft is over. If a draft cannot be read,
  the drafts stay as they were, with when they were read and what went wrong, and the next read
  tries again. The values behind the ranking are worked out when the page is first opened and
  every 15 minutes from then, or when you press "Refresh from Sleeper", so a trade of players
  during a draft may take that long to show. They are also worked out again once a game of the
  week has kicked off, since this week counts for a player
  [until his own game does](Fantasy-Football#player-values). When something they need cannot be
  read, the picks go on showing with the values there are, and a line above them says from
  when these are and why. The page tries the values again every 5 minutes, or when you press
  "Refresh from Sleeper". It can only say what went wrong when it has no values yet, or when
  nobody has looked at it for a day. A league with no draft to follow does not hold up the others
  when its rosters cannot be read: it is listed without your team's name. **Show 15 more** lists
  more of the players still there, as `#/draft?top=30`. Each league's name leads to its Values
  tab. Between seasons it goes on for a dynasty league's rookie draft, as `draft` does.
- **League page.** Six tabs. Lineup has the recommended lineup with a confidence for
  each call and the reasons behind it, and the bench with the chance each player outscores
  a starter, or why there are no calls, in `start-sit`'s words. Matchup has what
  `matchups` prints: the chance to win the week's matchup, or in a playoff round over two
  weeks the round, as set and with the changes, the riskier or steadier choice, and both
  teams' starters with their points and spreads. In a guillotine league it has the chance
  to survive the week's cut in their place, with the table of teams left and your starters.
  Waivers has the waiver targets, each with a bid and who to drop for him, or to move to an open
  reserve spot.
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
  seasons they count, and so does its Waivers tab, as [`waivers`](Fantasy-Football#waivers) does then. The
  Leagues page links to the Values tabs under its line that the season is over, and an address
  from before the league was renewed shows the renewed one.
  Where the command line's notes name
  `sportstools backtest`, `start-sit` or `waivers`, the notes on these tabs, the alerts and
  the review name the Backtest page and the league's Lineup and Waivers tabs.
- **Promotions.** What `promos` prints: each active promotion in `promos.toml` with its
  best play, and a hedge where one is worked out. Promotions that are over are left out and
  named. Opening the page leaves them in the file; reading prices, adding a promotion or
  removing one takes them out, as `promos` does. Under each best play is **Log this bet**, and under
  its hedge **Log the hedge**. Place the bet yourself in the sportsbook's app first: the
  button only records it in your bet log, and it places no bet and reaches no sportsbook. The form opens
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
    which number it has. A bet on a son is not taken for one on his father when a book lists
    both: see [how a bet in your log is known](Betting#smart-bets).
  - When your log cannot be read, the page says so above the promotions, with the reason. A
    bet you have logged already is then shown as if you had not, and none can be logged until
    the log can be read. A price checked for a same-game parlay says so too. With bankroll
    rules, the page shows the reason and no promotions.
  - A deposit match, and a bet-and-get over several bets, have no button, since their
    wagering is no one bet: log each bet with **Add a bet**.
  - A no-sweat bet, parlay insurance, a bet-and-get and a King of the Court are logged as
    ordinary bets, since the log holds no refund or reward. A boosted price is logged at the boosted odds, so its
    closing-line value counts the boost. An Early Win paid early on a team that then loses is
    settled as won.
  - A futures bet is logged on its competition and gets no closing price.

  Under a parlay boost, each same-game parlay listed has a box for the price the book's app
  offers. Checking it says what `promos --same-game N --price ODDS` says, with the `bets add`
  command that logs it when it is worth taking. A check uses the prices the page shows and
  reads none, so it costs no credits, and a pair that has changed since the page loaded is
  not checked. That goes by its games as well as its name: when two teams meet twice, both
  games can list a pair of one name. Nor does an open form go over to the other pair when new
  prices change the order or a game begins. Under a price worth taking is the same
  **Log this bet** form, which opens with the price checked and its stake, for you to change to
  what the app gave you. It adds the bet to the log as that command would, with its legs
  matched to the game. It checks the odds you give again first, so a price not worth taking is
  not logged. Once the parlay is in your log for that promotion, from the form or the command,
  the page says so and does not log it again, though you can still check its price. New prices
  can change what a price is worth, and so can other terms of the promotion, as when you
  change `promos.toml` by hand. A game that moved to another time changes the command. A check
  made before that goes, and the page says to check the price again. The price you typed stays
  in its box.

  **Add a promotion** adds one to `promos.toml`, with a box for each setting its kind
  takes, and makes the file when there is none yet. It goes at the end of the file as a
  `[[promotion]]` table, as you would type it. Promotions that are over are taken out, and
  every other line already there stays as it was. A promotion that is over already, or that
  has the name of another still on offer, is not added, and a value that cannot be used is
  named by its box, such as "Fill in Amount, in dollars."
  Under each promotion, **Remove** takes it out of the file once you have used it, with
  the comment lines just above it, after asking. Neither reads prices.
- **Smart bets.** What `smart-bets` prints with its defaults, with the stakes held to your
  bankroll rules when your rules file exists. It opens on the NFL. **Sport** shows the NBA,
  the NHL, college football or college basketball instead, each only while your
  [Pennsylvania markets list](Betting#pennsylvania-markets-list) has its moneylines, spreads
  or totals. Each sport has its own prices and its own cost, which the button says, and
  choosing one reads nothing. Out of season a sport has no games to list, and the page says
  so. How often a whole-number line pushes has been measured for the NFL only, so the page
  says that another sport's edges on such lines are a little high. Player props are read
  with `smart-bets --props`, not here.

  Under each bet, **Log this bet** opens a form with the odds and the stake listed, for you
  to change to what the sportsbook's app gave you. Place the bet in the app first: the form
  only adds it to your bet log. It is matched to its game, so it can get a closing price,
  and its stake counts at once toward what the other bets on the list can be. A bet already
  in your log is not logged again, and the page says which number it has. It gets no new
  stake, so what your bankroll rules leave goes to the bets you have not placed yet. Adding a
  note to a bet logged here changes none of that, unless the log's history cannot be read: the
  bet is then listed as new, and the page says above the bets that one can be, and why. A bet
  logged with a note, as one for a promotion is, counts as another bet, and so does a bonus
  bet or a boosted one: when it is on the same side and line at the same book, the form names
  it, so that you do not log one bet twice. `smart-bets` gives a bet in your log no new stake
  either. A bet no longer on the list, as when prices were read again since the page loaded,
  is not logged either, and the page says how to log it yourself. When your log cannot be
  read, the page says so above the bets, with the reason, and lists a bet you have logged
  already as a new one. With bankroll rules, it shows the reason and no bets, since your
  stakes depend on the log.
- **Check a price.** What [`bets check`](Betting#check-a-price) says of a price you read in a
  sportsbook's app, at FanDuel, DraftKings, BetMGM or Fanatics: what it is worth by the other
  books' prices, and what to stake. Choose the book, the sport and the market, and the form shows
  the boxes that market needs. Its player props are those on your
  [Pennsylvania markets list](Betting#pennsylvania-markets-list), and **Another player prop** takes
  any other by the odds provider's name for it. Type the line and the price as the app shows them,
  with their signs. The button says the most the check can cost, 1 or 2 credits. A team, a day, a
  side, a line or a sign that is missing or wrong is said before any is spent, but a player's name
  or a line that no book has is found only once the prices are read.

  Under the answer, **Log this bet** opens the same form as on the Smart bets page, once you have
  placed the bet in the app. It is matched to its game, and you can log it whether or not it was
  worth a stake. Once the game has started, it is logged as placed when you checked its price, and
  the page says so. A price that cannot be judged has no such form, as is usual for an anytime
  touchdown: log that bet with **Add a bet**, on the Bets page.
- **Bets.** What `bets report`, `bets list`, `bets bankroll` and `bets summary` print, on
  three tabs: the log with its return and closing-line value, the bankroll rules and where
  they stand, and the year's record. The log can be narrowed to the open bets. **Add a bet**
  logs a bet you have placed with the fields of `bets add`, and says what that command
  would: the game can be looked up by a team's name, which costs no credits, so the bet can
  get a closing price. A bet at Fanatics can be logged too, but gets none, since no prices are
  read there ([Bet log](Betting#bet-log)). The game is looked up in the sport chosen, the NFL
  unless you pick college football, the NBA, college basketball, the NHL or MLB, as `--sport`
  does. Under each open bet, **Settle** records how it ended, as `bets settle` does, with what the book
  paid back for a cash-out, and says when the bet counts from and the year's record it is in.
  The form has no box for the date, so for a game of an earlier year it gives the `bets
  settle` command that moves the bet to that year. Under each settled bet, **Change result**
  opens the same form at the result it has, with a box for the reason, as `bets settle --reason` does: the service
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
  test, as [Lineup alerts](Fantasy-Football#on-your-phone-before-each-round-of-kickoffs) describes.
  A device whose push service said that its notifications had ended, or whose address or a
  key the service could not use, shows them as off, and turning them on there again gives it a
  new address.
  Under **Backups and watches** it says when the last backup was made, when it was last
  copied off the server and when each watch last looked, and marks one that has stopped or
  keeps failing, with which log shows why. It marks the lineup alerts and the weekly digest
  too while every device's push service refuses their notifications, or once the last device
  was dropped as its push service said that they had ended or as it could not be sent to,
  with what to do.
  [Hosting](Hosting#when-a-backup-or-a-watch-needs-a-look) has when one is marked, what to do
  then and the notification that says so. Only those that have run are listed, so a computer
  that never ran a watch or `backup --nightly` shows none. There, Ctrl+C takes a watch's line
  out. One whose window was closed instead is marked half an hour after it should have looked
  again, until it is run again.

Under every page is the notice at the top of the repository's
[README](https://github.com/JustinGOrefice/SportsTools/blob/main/README.md): a personal project,
affiliated with nobody, not betting advice, for people aged 21 and over, with the
1-800-GAMBLER helpline. Its words are the service's, and a test holds them to the README's.

The leagues, alerts, league and exposure pages have a **week picker**. It lists this week
and the later weeks of the season that have games, and marks this one. The week you pick
stays in the address as you move between pages. A week that is over is not shown, because
each lineup is read as it is set now. The page links instead to that week's review, which
grades the lineup you set then, as `sportstools review --week 8` does for week 8. A
season that is over links to the review of the whole season. After week 18 that is what each
of these pages shows, a league's Playoffs tab and the weekly digest included, until there is a
week 1 of the next season to look at and you have a league in it. Only a dynasty league's
Trade and Values tabs [go on](Fantasy-Football#between-seasons), and its Waivers tab, which says [when moves open](Fantasy-Football#waivers).

"Refresh from Sleeper" on a page asks Sleeper again instead of using the cached answers.
The first page after the service starts takes longer, because it loads past results and
measures the spread of past projections.

**Opening a page never spends credits of The Odds API.** The Promotions and Smart bets
pages show the prices last read, by either the app or the command line, for up to 24
hours, with when they were read and each price's own age. Choosing another sport on the
Smart bets page is free too. Only the "Read prices" button
reads new ones, on the Check a price page only "Check this price", and on the Bets page only the
two buttons that read closing prices. Each
button says what the read costs in credits before you press it, and prices under 10
minutes old are reused at no cost, as on the command line. Before any prices are read,
the Promotions page lists your promotions as you entered them.

The service reads your leagues, your promotions, your bet log and your bankroll rules. It
changes none of them but the bet log and the promotions file. It changes the bet log only
when you add, match, name the player of, settle, correct or remove a bet or read closing
prices on the Bets page, or log a bet on the Promotions, Smart bets or Check a price page, as
the `bets` commands would, keeping the row of a bet as it was in the log's history when you match it to its
game, name its player, correct it, change its result or remove it, and the promotions file
only when you add a promotion, remove one or read prices on the Promotions page. It
cannot change a lineup, make a waiver claim or place a bet: those stay with Sleeper and
you. The pages load nothing from outside the service: no fonts, scripts or logos. Besides the answers it
caches in your user cache directory, as the command line does, the bet log with its
history and the promotions file, the only things it writes are the backtest runs it keeps,
the devices that turn notifications on, which **Add a bet** forms logged a bet and, on a
network, a hash of each login's token, in the SQLite file described under
[Backtest](Betting#backtest). Of such a form it keeps a hash, the bet's number, a hash of the
bet and when it was logged, and neither hash tells anything of the bet.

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
button. If the service could not save a login in its file, the page says that it also ends
when the service stops. After five wrong passwords in a row, each one makes the next try
wait twice as long, from a second up to a quarter of an hour.

The session is a random token in a cookie that the page's scripts cannot read, sent only
over https and only with the app's own requests. The service keeps only a hash of it, in
the SQLite file described under [Backtest](Betting#backtest), so logging out ends the session even
for a copy of the cookie. [Hosting](Hosting#hosting) runs it on a server, where only your own
devices can reach it.

If the service cannot delete the hash from the file at a logout, as while another program
is writing to it, it refuses the session all the same and tries the delete again until it
works: at the next login, when a page is opened a minute or more after the last try, with or
without a session, and once more as it stops. Only the running service knows that the
session ended, so if it stops and the delete has not worked, a copy of the cookie works
again once it starts. The login page says so after such a logout. If someone else may have a
copy, set a new password and start the service again, which ends every session.

On any address, the service refuses a request larger than 256 KB, with a login or without.
Only a very long text, pasted into a box such as a note, makes one that large. The page then
says to shorten it, or, for one over 300 KB on a server, only that the service answered with
an error (HTTP 413).

It also holds at most 100 connections open, far more than your devices use. When another
comes, an old one is closed: the one that has waited longest for its request to arrive or, when
most are being answered, the one that has been longest without an answer. So connections that
stall do not keep the app from answering. Over https a connection counts once it is set up, and
one that never gets that far is dropped after a minute.

## Installing it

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
keeps an answer. When the service cannot be reached, each page says what to check, by the
address the app was opened at, since a browser does not tell an app why nothing answered:

- **On the service's own computer:** start the service, with the command that does.
- **On your home network:** that the device is on the same network as the computer, that the
  service is running there, and that the certificate, which lasts a year, has not run out.
- **On a server:** the device's connection, then, after a minute's wait, its certificate.
  [Hosting](Hosting#day-to-day) says more.

When you send a form, such as **Add a bet**, and its answer is lost, the service may have done
it all the same. The app then says first: "This may have gone through. Look before you try
again." What to check comes after that. It says so whether nothing came back, a server answered
in the service's place or the answer broke off on the way. What you typed stays in the form, and
so do the odds and the stake that a form to log a bet opened with. The page reads itself again
every five seconds for a minute, or until the service answers if that takes longer, as the
service can still be at work on what you sent. Under Add a bet's button the page also says
whether the bets below were read before you sent it, since, or a minute or more after. Look for
the bet once it says the last. Promotions and Smart bets can stop listing a bet whose answer was
lost, as when its game begins. The message then goes to the top of the page with the bet's name,
and says to look for it on the Bets page. It stays there until the bet is known to be in the log,
or you leave the page or choose another sport. It goes there too when you check a same-game
parlay's price again, since that closes the form under it. When an answer comes once the form is
gone and the bet was logged, the top of the page says what was logged instead, until the page
lists the bet as in the log, or you leave the page or choose another sport. Check a price does not
read itself again. Its answer goes when you change a box, and the message then stays under the
form until a check finds the bet in the log or you leave the page. Logging in or out and checking
a price still say to try again, as a page does, since doing that twice does no harm. When the service
refuses a form, it says why in its own words, and nothing is in doubt.

Pressing **Log this bet** again with nothing in the form changed does not log the bet twice. The
service knows the form and says again which bet it logged. It does the same when the browser
sends the form again by itself. It works the answer out from the log as it is now, so a bet you
corrected since is given as corrected, and the line on a stake over your bankroll rules can come
or go. It knows a form for at least a day, also after it was started again. Once you change
anything in the form, or fill it in anew, it is another bet and is logged as one, so look for the
first before you do. If the bet is no longer in the log, as when you removed it or restored an
older log from a backup, the form logs it again.

### On a phone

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
