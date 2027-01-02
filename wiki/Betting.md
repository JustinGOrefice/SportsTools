# Betting

This guide covers promotions, market prices, the private bet log and backtests. SportsTools never logs in to a sportsbook or places a bet.

## Promotions

`sportstools promos` values each promotion you hold at FanDuel, DraftKings or BetMGM and
picks the bet that makes the most of it. You enter your promotions in `promos.toml`, by hand
or with the web app's **Add a promotion** form (see "Web app" below):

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
an Early Win or a King of the Court. So a boost for college basketball alone says `sport: basketball_ncaab`.

A promotion is over once its `expires` has passed, or once its `kickoff_to` has, since
none of its games is left to bet on. `promos` and `promos --list` take it out of the file
as they read it, with the comment lines just above it, and say which ones they took out. The
web app does the same when you read the promotions' prices, add a promotion or remove one.
Opening its Promotions page changes nothing in the file: a promotion that is over is left
out of the page, which names it. Every other line stays as you typed it. A file that cannot
be cut up safely, such as one with its promotions written as inline tables, is left as it
is, and a promotion that is over is only left out of the report.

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
  parlay boosts, parlay insurance, a boosted price on one named bet, Early Win and King of
  the Court.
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
- **SGP+ and SGPx.** FanDuel's and BetMGM's SGP+ and DraftKings' SGPx put a same-game parlay
  and legs from other games in one bet. For a boost with `sgp_plus = true`, or with "It also takes SGP+ or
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
  not measured at all, and says so when the player list could not be read. A father and a
  son in one game are told apart by the suffix in their names. A suffix that only Sleeper or
  only the books write does not matter, unless one book prices both of them: then the one
  Sleeper does not list is left unpaired, and not taken for the other. A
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
  promotion has to give the day of its game in `kickoff_to`: without it, the bet would pass
  to the team's next game once this one is over. Its `expires` does not stand in for the
  day, since the team can play again before then. A boosted price in the file without the
  day shows no bet and has nothing read for it, and the report asks for the day. The Add a
  promotion form asks for it too. When the game has kicked off, the report says so. Part of
  a name that fits two players, or both teams, is not guessed at: the report names the bets
  it fits. It also shows what the books pay for the same bet without the boost, and the
  hedge when the book it goes to prices the other side, at the longest price it has there.
  That book need not show your side as well. Only the markets read are searched, so name a
  player's points and their alternate lines both to have a hedge looked for in both.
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
  team's moneyline at the book it goes to: when the team leads and loses, both are paid, so
  what the hedge locks in is the least it ends with, and the report says when the best play
  with a hedge loses money on average. A promotion for another sport says why it is not
  valued there, and its prices are not read; `promos --list` shows its sport. The
  play-by-play is from SportsDataverse's ESPN release (Data: SportsDataverse
  (sportsdataverse.org), CC BY 4.0) and the closing win chances from Bet Better
  (betbetter.world), [10.17632/5mygfmbjsj.1](https://doi.org/10.17632/5mygfmbjsj.1),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Neither is kept in the
  repository; `ROADMAP.md` has the figures and the check on seasons the fit did not see
  ([#189](https://github.com/JustinGOrefice/SportsTools/issues/189)).
- **King of the Court**, which DraftKings runs on some NBA nights, shares a pool of bonus bets
  between everyone whose qualifying bet was on the player with the night's most points,
  rebounds and assists together. The bet itself need not win. It is
  `kind = "king_of_the_court"` with `stake`, the smallest bet that qualifies, `pool`, the
  bonus bets shared out, and the night, given as both `kickoff_from` and `kickoff_to`. Add
  `min_odds` where the terms have one.
  - **Who could lead.** Each player's chance comes from the books' points, rebounds and
    assists lines, read at a credit for each game of the night. Books add them on the day, so
    read them then, and before the first game. A game already under way is not counted, nor is
    a player no book has a line on yet. Either makes every other chance too high and every share
    too low. The report says when games have started, names those with no lines yet, and says how
    many players it counted in each of the others. It cannot tell when a game is already over, as
    the free list of games leaves it out, so a read after the first game can miss one.
  - **What a share pays** depends on how many people backed the leader, which nobody knows
    beforehand. The tool takes 80,000 people to enter, or your own `entrants`, and takes them
    to back each player as often as he leads. So a likely leader pays little and a long shot a
    lot, and every player is worth about the same on average.
  - **The best play** is then the qualifying bet that gives the least away, and not a call on
    who will lead. Under it the report lists each player with a 2.5% chance or more, the share
    he is likely to pay and the cheapest bet on him, for you to choose a likely small share or
    an unlikely large one.
  - **How sure it is.** How far players land from what is expected of them was fitted by
    `scripts/night_leader.py` on NBA box scores (Data: SportsDataverse (sportsdataverse.org),
    CC BY 4.0), and the chances held up on 231 nights the fit did not see. They could not be
    checked on past prop lines. The share is a rough guess, from six nights' reported shares.
    `ROADMAP.md` has the figures
    ([#190](https://github.com/JustinGOrefice/SportsTools/issues/190)).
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
- **A name written two ways.** Books write a player's name differently, such as "Jr." at one
  and "Jr" at another. Names are matched without their accents, punctuation, dashes and suffixes,
  and with letters such as "ø", "ł" and "æ" read as "o", "l" and "ae",
  so that is one player: every book's price counts toward the fair chance, and a hedge is found
  at the other book. The report gives the name as the promotion's own book writes it, and a
  boosted price finds its player whichever way you wrote the name. When one book lists two
  players that only a suffix tells apart, such as a father and a son, a suffix counts in their
  names at every book. A book that lists one player twice at one number, as "Jr." and "Jr" or with
  an accent and without, counts once when its prices for him there are the same. The
  [smart bets](#smart-bets) and the [closing prices](#bet-log) match names the same way.
- **A team named by a part of its name.** A team in `games` or as a side is found without its
  accents, punctuation and dashes too, so "St Sample" finds "St. Sample". What you write has to
  begin where a word of the name does, so it does not find "West Sample". One word alone can also
  be the end of a longer one, as "Birds" is of "Seabirds". `games` covers every team that fits:
  "Example" covers the games of "Example Town" too, and a kickoff window can leave one of them
  out. A boosted price is on one game and one side, so there a team's whole name goes before a
  part of another's. A blank name fits every team, so a file with one is refused.
- **A team with no game.** When no game listed at the read has a team in `games`, as after a slip
  in the name, the report names it and says to check the name and the sport, and any other team in
  `games` is still used. When the teams are listed and no game of theirs is still to kick off in
  the promotion's days, the report says that. "No current market fits this promotion's limits." is
  what it says when the odds or the markets keep every bet out, or when no game of the sport is
  left at all. A futures promotion names an outcome that no book read prices in the same way.
- **A moneyline with a draw.** One book could price the draw in a moneyline, as in boxing or
  mixed martial arts, where another leaves it out. Those are two bets: a draw loses the first
  and returns the stake of the second. So a bet's fair chance comes only from the books that
  price the draw as its own book does. Where the draw is priced at either of the two books there
  is no hedge, since a bet on the other side would not cover it, and the report says so. A book
  that shows one side alone does not say which bet it has, so its price gets a fair chance, and
  is used as a hedge, only when the books that show both sides agree. The [smart bets](#smart-bets), a
  [price typed in](#check-a-price) and the [closing prices](#bet-log) go by the same rule.
- **A side at two prices.** When one market of a book has a side of a line at two prices, such as
  an over at -125 and again at +110, nothing says which is right. So neither is used: no bet or
  hedge is taken at them, and the book counts there for neither side of that line in the fair
  chance. When that leaves a play with no hedge, the report says so, and for a boosted price it
  names the books with two prices for the bet. The line's other side can still be bet or hedged with,
  if it is there at one price. One price in the main market and another among the alternate lines
  are both real, and the longer one is taken. When both were read, and the main one has your side at
  two prices and the other at one, the bet is logged as an alternate line, since a main line closes
  from the main market alone. The [smart bets](#smart-bets), a [longer price at
  another of your books](#check-a-price) and the [closing prices](#bet-log) go by the same rule.
  A side can also be there twice at one price. The book then counts by an estimate, as for a line
  with one side, if it has a line near it in full. So where a report says that a book "does not
  price each side of this line once", the book has one side alone, or a side twice. When a side
  there twice is all that keeps a book from giving a fair chance, and no other book gives one, a
  boosted price and a [price typed in](#check-a-price) name the book, so you can look in its app.
- **Fair chance** is the average, across up to ten books that show the same line, of each
  book's prices with its margin removed. **Expected value** is what the promotion is worth
  on average at that chance. Both are estimates.
- **Best play** has the highest expected value. **With a hedge** has the most profit that
  is locked in by betting the other side at another of your books, with the chance of a push
  counted, and it can be a different bet; for an Early Win, whose hedge locks in about
  nothing, it has the highest expected value with the hedge. A FanDuel promotion is hedged at
  DraftKings, and a DraftKings one at FanDuel. Parlays get no hedge, and nor does a BetMGM
  promotion, because BetMGM's terms count hedging with bonus funds as abuse. No hedge is sent
  to BetMGM either. Where the plays of two BetMGM promotions are on both sides of a game, each
  says so, and not to place both: the same terms count that as abuse too. A smart bet and the
  bets in your log are not compared with them.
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
  - No hedge is worked out: one bet at another book cannot cover every way a futures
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
  side, above). The report says how many of those books counted by an estimate, and in
  how many of the games the props were priced. A prop market is read only where the
  Pennsylvania markets list has it at the promotion's book, so add it there first (see
  [Odds](#odds)). A parlay boost's `markets` can name player props the same way, read
  the same way; each prop is then a leg the parlay can use.
- **Alternate lines.** Most boosts take any spread or total, alternate lines included, and a
  bonus bet or a no-sweat bet is worth most at long odds, which a game's alternate lines
  often have when its moneyline does not. So a profit boost, a parlay boost, a bonus bet and
  a no-sweat bet can name `alternate_spreads` and `alternate_totals` in `markets`, beside the
  main markets, or you can tick them on the web app's Promotions form. They are read like a
  player prop: one game at a time, at a credit a market a game, in the games `games` names, or
  else in every game still to kick off, up to `--max-credits`. So a promotion that does not
  name them reads none: if a bonus bet's best play looks poor, name them with a game or two.
  Each line is valued with the main spread or total at the same number, at every book that
  shows it in either, each book once, so one book's main line counts for another book's
  alternate. A hedge is looked for among the main and alternate lines of the book it goes to,
  at the longest price. A parlay boost's parlays across games can take an alternate line as a
  leg; its same-game parlays stay on each game's moneyline, main spread and main total.
  Alternate lines are where whole numbers, which can push, are most often offered: see the
  next point.
- **A whole-number line can push.** A spread of 3 or a total of 44 can land exactly on the
  line, and the stake comes back. The books' prices leave that out, so for an NFL spread or
  total on a whole number the tool counts the chance of a push before it picks a bet, from
  the same past results the [smart bets](#smart-bets) use. The report says beside the play
  how often past games ended on that number, what comes back then, and that the expected
  value counts it. Every spread, main or alternate, goes by its game's own spread: for an
  underdog of 7 that gives 3 points, the tool counts how often underdogs of about 7 won by
  exactly 3, about one game in twenty, and not how often a favourite of 3 did, about one in
  ten. The game's own spread is the middle one of the books' main spreads, or halfway between
  the middle two, so it can be a number no book offers: with two books at 3 and two at 2.5 it
  is 2.75, and the report on a main spread of 3 then names the games that closed near 2.75.
  Where only alternate spreads were read, it is the one priced nearest to even. Either way it
  costs nothing to find. If the prices cannot tell, the line goes by its own number. A total,
  main or alternate, always does. What a push leaves of a promotion is a careful reading and
  not the books' own words, so check your promotion's terms:

  | Promotion | What a push is counted as |
  |-----------|---------------------------|
  | Profit boost, no-sweat bet, boosted price | The stake comes back, and the promotion is used up |
  | Bonus bet | It comes back as a bonus bet, worth 70% of its face value |
  | Bet-and-get | The stake comes back, and no reward is earned |
  | Deposit match | The bet does not count as wagered and is made again, so the value is the same |
  | Parlay boost, or a profit boost on a parlay | The leg comes out, and the legs left are paid at their own prices multiplied, with the boost the promotion gives for that many legs, if any |
  | Parlay insurance | The leg comes out in the same way, and no refund is earned if another leg loses |

  A hedge on the same number pushes with the bet, so nothing is locked in then: the report
  gives what the hedge locks in if it is not a push, how often it is one, and what comes back.
  The play with a hedge is picked with that counted. Same-game parlays, SGP+ and SGPx, player
  props and other sports leave the chance out, and the report says so beside the play. The
  results are read only when a line that can push is among the prices, and kept for a day. If
  they cannot be read, the report says so once and the values leave the push out.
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
- **A game the odds provider no longer has.** The list of games is kept for an hour, so a game
  on it can have been postponed or moved when its own prices are read. The promotion it was
  read for names the game, and the rest of the report is shown. A boosted price on it has
  nothing to be set against, unless the read of every game at once brought its bet. A promotion
  over several games goes on without that game's player props and alternate lines. A bet can
  still be on the game's moneyline, main spread or total, when the read of every game at once
  brought those, and the report then says to make sure the game is still to be played. To look
  again, read the prices once the hour is over, or with `--refresh` on the command line.
- Player props are for a profit boost or a parlay boost, and alternate lines for those, a bonus
  bet and a no-sweat bet. The other kinds look for their best play among moneylines, spreads
  and totals alone. Each market a promotion needs costs one credit, and a promotion's own
  terms still decide what qualifies. Read them before you bet.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Every time is shown in Eastern time.

## Smart bets

`sportstools smart-bets` lists the FanDuel, DraftKings and BetMGM prices that pay more than
the fair price, largest edge first, with a stake for each:

```bash
uv run sportstools smart-bets                                  # stakes as a share of a bankroll
uv run sportstools smart-bets --bankroll 500                   # stakes in dollars
uv run sportstools smart-bets --bankroll 500 --max-stake 5     # with your own maximum stake
```

Once you have set your [bankroll rules](#bankroll-rules), plain `sportstools smart-bets`
shows stakes in dollars that stay inside them, and the two flags can only lower a figure.

With made-up prices and `--bankroll 2000`:

```
Smart bets for the NFL at Thu Dec 10, 4:00 PM EST
1 price at FanDuel, DraftKings and BetMGM beats the fair price by 1% or more, in 1 upcoming game.
Stakes are 25% of the Kelly amount on a budget of $2,000.00, with at most $40.00 on one game. Together they come to $2.93.

1. Dallas Cowboys moneyline +195 at FanDuel
     Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST
     Fair chance 34.3% from 6 books, which is a fair price of +192. Price seen 6 h 0 min ago.
     Estimated edge: 1.1%, or $1.14 for each $100 staked.
     Stake: $2.93, which is 25% of the Kelly amount.
     DraftKings has the same bet at +180.
     BetMGM has the same bet at +175.
```

- **Fair chance** is the same consensus the promotions use: the average, across the books
  that show the same line, of each book's prices with its margin removed. Your own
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
- **With `--bankroll` and no bankroll rules**, your own money on open bets counts toward the
  maximum stake on their games in the same way, and the list names the open bets it could not
  count. The budget is the one you give: give what you have now, since the money on open bets
  is not taken off it. There is no loss limit without rules.
- **A bet in your log already** gets no new stake, as on the web app's Smart bets page. The
  list says "nothing more, because this bet is in your log already", and what your limits
  leave goes to the bets you have not placed yet. A bet is known by its book, game, side and
  line, and a prop by its player too, so one logged in your own words is known once
  `bets link` has matched it to its game. Adding a note later changes nothing, as long as the
  log's history can be read (below), but a bet logged with a note, as one for a promotion is,
  counts as another bet. A player's name counts without its suffix, so one you typed without
  its "Jr." is still his. Only when one book lists two players that a suffix tells apart in the
  bet's market, such as a father and a son, are they two bets: "Pat Shooter" in your log is then
  the father, and a bet on "Pat Shooter Jr." gets a stake and can be logged. If the son's bet is
  in your log without the "Jr.", put his name right with `bets edit`, or **Correct bet** on the
  Bets page, and it is known as his again. When the two are a Jr. and a Sr., a name logged with
  neither counts as a bet on both until you put it right. The web app goes by this on every page
  that logs a bet it lists.
- **A log that cannot be read** does not stop the command when you have no bankroll rules. The
  list says that it could not be read and why, with the first problem and how many more there
  are. No bet is then looked for in it, so one you have logged already can be listed with a new
  stake, and with `--bankroll` no open bet counts toward its game's maximum stake.
  `bets report` names every problem.
- **A log's history that cannot be read**, `bets.history.csv`, does not stop the command, with
  bankroll rules or without. Your open bets still count on their games, but the list cannot
  tell whether a note was there when the bet was logged, so a bet whose note you added later can
  be listed as new. When a bet listed may be one of those, the list says so and why. Look in
  your log before you place it.
- **A whole-number line can push.** A spread of 3 or a total of 44 can land exactly on
  the line, and the stake comes back. The books' prices leave that out, so for an NFL
  spread or total on a whole number the list says so and works the chance of a push into
  the edge: the share of past games that landed on the line, among the 400 or more games
  since 2015 whose closing line was nearest to it, from nflverse's results. A favourite of
  3 won by exactly 3 in about one game in ten. Where a book's spread is not the middle one
  of all the books', the games counted are those that closed nearest to the middle one, or to
  halfway between the middle two, and the list says which they are and who had to win by how
  many. `scripts/alternate_pushes.py` measures that way of counting on past seasons. The fair
  price and the stake are the same with or without a push; only the edge shrinks. The results
  are read only when such a line could make the list, and kept for a day. If they cannot be
  read, the list says so and each such edge is a little high. The chance has been measured
  for the NFL only, so a list for another sport that has such a line says that its edge is a
  little high.
- **Player props** are read with `--props`, one game at a time, which costs a credit for
  each market in each game, so the command says what the read would cost first:

  ```bash
  uv run sportstools smart-bets --props player_pass_yds --cost          # the cost, nothing read
  uv run sportstools smart-bets --markets --props player_pass_yds --games Chiefs Lions
  ```

  `--markets` with nothing after it leaves out the moneylines, spreads and totals, and
  `--games` reads only the games those teams play. The list names a team that is in no listed
  game, and says so when no game of the teams is still to kick off. Props that could cost more
  than 20 credits is not made unless `--max-credits` allows it; prices kept from the last ten
  minutes are not counted. A prop's fair chance is the consensus where four books price
  both sides of its line. Where none does, it is estimated from the nearest line they
  price in full, as for [profit boosts](#promotions), and the list says how rough that
  is. A prop is listed only where your Pennsylvania markets list has it. A whole-number
  prop line can push too, and that chance is not counted, so its edge says it is a
  little high. A game the odds provider no longer has is named, and the others are read.
- `--min-edge 2` lists only edges of 2% or more. `--markets h2h` reads only moneylines:
  each market read costs one credit, and prices are reused for ten minutes unless you
  pass `--refresh`. `--sport` reads another sport by its key at The Odds API. The web app's
  Smart bets page has the NFL, the NBA, the NHL, college football and college basketball.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Bet only what you can afford to lose: 1-800-GAMBLER is free and
confidential.

## Check a price

`sportstools bets check` says what one price in a sportsbook's app is worth before you bet it.
You type the bet and its odds, at FanDuel, DraftKings, BetMGM or Fanatics, whose own prices the
tool does not read. It is judged by the other books' prices:

```bash
uv run sportstools bets check --book fanatics --game Chiefs --market spreads --point -6.5 --odds +104
uv run sportstools bets check --book fanatics --game Chiefs --market totals --pick over --point 47.5 --odds -105
uv run sportstools bets check --book fanduel --game Chiefs --market player_pass_yds \
  --player "First Last" --pick under --point 249.5 --odds -110
```

With made-up prices and bankroll rules, the first of these starts:

```
Worth a stake: Kansas City Chiefs -6.5 +104 at Fanatics
  Stake: $3.54, which is 25% of the Kelly amount.
  Fair price: -102, from a chance of 50.5% across 5 other books.
  Estimated edge: 2.9%, or $2.95 for each $100 staked.
  It is worth a stake at +101 or better.
  Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. The oldest of the other books' prices was seen 4 min ago.

If you place it, log it with:
  uv run sportstools bets add --book fanatics --game 'Kansas City Chiefs' --kickoff 2026-12-13 --market spreads --pick 'Kansas City Chiefs' --point -6.5 --odds +104 --stake 3.54
```

It logs nothing, and it never connects to a sportsbook: you read the price, and you place the bet.
The web app's [Check a price](Web-App) page does the same with a form.

- **The options** are those of [`bets add`](#bet-log). A moneyline or a spread is on the team
  named with `--game` unless `--pick` names the other. The game is the team's next one unless
  `--kickoff` gives its day. When two teams play twice that day, as baseball's can, it is the first
  of the two still to start, or the one at the time you add, as in `--kickoff 2026-07-04T19:05`.
  Give a line by its number, main or alternate, in `h2h`, `spreads`,
  `totals` or the player prop's own market. An app's "25+" is over 24.5. The odds and a spread's
  line need their sign, since 105 typed for -105 would look like a better price than it is.
- **The first line** is the answer:

  | It says | When |
  |---------|------|
  | Worth a stake | The edge is 1% or more, the least that the smart bets list |
  | Check this first | The edge is 5% or more, which usually means a slip in what you typed, or a price that has moved |
  | A good price, but no stake | Your bankroll rules, or your open bets on the game, leave nothing for it, or the stake comes to less than a cent at your bankroll |
  | In your log already | You have logged this bet, so it gets no new stake |
  | Too close to call | The edge is above 0 and under 1% |
  | Leave it | It pays less than the fair price, or about the same |
  | Too few books to judge | Fewer than four other books price the line |
  | Cannot judge | No fair price can be worked out, with the reason: no other book shows that number, for one, and then which numbers they do show |

- **Fair chance.** It is the consensus the [smart bets](#smart-bets) use, at exactly the number you
  typed, but without the book you are betting at, so that its price does not vouch for itself. The
  smart bets count that book too, so the two can show slightly different edges for one bet.
- **Four other books** have to price the line before there is a stake. With fewer, the fair price
  and the edge are still shown, and said to be rough.
- **An under** on a player is often shown by few books, as most show their other lines with the
  over alone. When too few price the under and more price the over at that number, its chance is
  what the over's leaves of 100%, and the answer says so.
- **The stake** is held to your bankroll rules and your open bets on the game, as a smart bet's is.
  Without rules, `--bankroll` gives it in dollars. The open bets on the game are listed.
- **The least to take** is the lowest price that would still get a stake, for when the app's price
  moves as you place the bet. A longer price for the same bet at another of your books is named.
- **Where it is logged.** The first line names a player prop's market, as in "(player_points)", and
  says when a spread or a total is an alternate one. The command and the page's form log the bet
  there. It is the main market, unless your book shows your number only among its alternate lines,
  or has another as its main line, or has your side at two prices in the main market and at one
  among the alternate lines. Those lines are read only when they help the fair chance (see the next
  entry), so that one price is not always seen. When your side is at two prices in the market the
  bet goes in, the answer says that it gets no closing price there while it is.
- **Credits.** A check costs 1 credit, or 2 when the books' alternate lines help: for a spread or a
  total, when another book's main line is a different number, and for a player prop, when fewer
  than four other books have your number. Prices read in the last ten minutes cost nothing, such as
  those of a smart bets list for the same sport. `--cost` says the most that a check can cost now
  and stops, and `--refresh` reads the prices again. A team, a day, a side, a line or a sign that is
  missing or wrong is said before a credit is spent, as is a game that has started. A player's name
  or a line that no book has is found only once the prices are read, as is a game the odds
  provider no longer has.
- **Your Pennsylvania markets list** does not stop a check, since you are reading the price in the
  app. When a market is not on the list at a book it covers, the answer says so, and to make sure
  that the app is showing Pennsylvania's markets.
- **Not checked:** futures, parlays, a draw, a boosted price and a bonus bet. For a promotion, enter
  it and use [`promos`](#promotions). A prop that books price with one side alone, such as an
  anytime touchdown, has no fair price, so the answer gives the chance at which yours breaks even
  beside the chances that theirs imply.

## Pennsylvania markets list

`pa-markets.toml` lists the markets offered in Pennsylvania at FanDuel, DraftKings and
BetMGM, as confirmed in the apps or listed ahead of that. `promos`, `smart-bets` and the web app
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
`sport = "americanfootball_nfl_super_bowl_winner"`. It comes with these markets, at all
three books: the game lines of the NFL, college football, the NBA, college basketball, the NHL,
the Premier League and La Liga, and the winner of a boxing or MMA fight; alternate spreads
and totals and the title futures of the four football and basketball competitions; the
NFL props the same-game parlays use, the NBA's points, rebounds, assists, threes and
points-rebounds-assists, and the NHL's anytime goalscorer. Each entry's note says which of
them have been confirmed in the book's app and which are listed ahead of that, to cover
everything the books offer there. Pennsylvania's rules let the Gaming Control Board
approve the NFL's moneyline, spread and total as wagers on professional games (58 Pa.
Code § 1401a.6), but no book publishes its list of Pennsylvania wagers, so check a
market in the book's app before you rely on it, take out any it does not offer, and add
others as you see them. A market that is not on the list is never read, which also
saves credits, with two exceptions, and the answer says so for both: a college game's spreads,
which a same-game parlay boost reads to tell how a moneyline goes with the total ("College
basketball and college football", under Promotions), and a price you type into
[`bets check`](#check-a-price). A list that is missing or cannot be read stops `promos`,
`smart-bets` and `bets check`, and `SPORTSTOOLS_MARKETS_FILE` points to another file.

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
bets, so git ignores it. [bets.example.csv](https://github.com/JustinGOrefice/SportsTools/blob/main/bets.example.csv)
shows the columns with made-up bets, and a file to import needs only `placed`, `book`,
`event`, `market`, `selection`, `odds` and `stake`. `--file` reads another log, and `SPORTSTOOLS_BETS_FILE`
changes the default. A bet imported twice is added once, and a bet corrected in the log,
matched to its game or removed is not added again by importing a file that has it as it was.
Git ignores only `bets.csv`, its history `bets.history.csv`, names that start with either
followed by a dot, and `bankroll.toml`, so keep any other file of real bets outside the
repository.

- **Adding a bet.** `--game` takes part of a team's name and looks the game up at The Odds
  API, which is free, so the bet can be given a closing price later. It finds the team's
  first listed game. Accents, punctuation and dashes can be left out, in `--pick` too, so "Sao
  Example" finds "São Example" and "St Sample" finds "St. Sample". A team's whole name goes before
  a part of another's. What you type has to begin where a word of the name does, and only when no
  team has such a word is one word found at the end of a longer one, as "birds" is in "Seabirds".
  When you log a bet later than you placed it, pass `--placed` and the
  day of the game, as in `--kickoff 2026-12-13`: a game that has ended is no longer
  listed, so the tool will not guess. When two teams play twice that day, add the time the game starts, as in
  `--kickoff 2026-07-04T19:05`, or the bet is taken to be on the first. A bet placed in play, or on a game that has ended,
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
- **Fanatics.** The log takes a bet at Fanatics, with `--book fanatics`, as well as at
  FanDuel, DraftKings and BetMGM. No prices are read there, since The Odds API has Fanatics'
  on its paid plans alone. So no list has a bet at Fanatics, though you can
  [check a price](#check-a-price) you see there, and a bet there costs no credits and gets no
  closing price, beyond one in a file you import. `bets report` says how
  many such bets its closing-line value leaves out. They count everywhere else: in the
  results, the year's summary and the bankroll and, once matched to their games, in
  [`exposure`](Fantasy-Football#exposure) and the stake limits of `smart-bets`. `smart-bets`
  knows such a bet only at Fanatics, so it can still list the same side at another book.
  Before you log the first one, update every copy of the tool that reads the log, such as the
  one on a server: an older version cannot read a log with a bet at Fanatics in it.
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
  pays more, as eleven legs at -110 each do, says so, as a boosted price past it does, and a
  play whose other side is only there past it. The owner chose a limit on 2026-12-24
  ("A"), told that a bet at such odds now shows like any other, where one at -1e18 had
  stopped `bets list`, that a long parlay can pay more than +100,000, so a limit can refuse
  a real bet, and that a limit misses the likelier typo of a wrong digit, such as -1100 for
  -110. Claude had recommended no limit. Claude's choices, not the owner's, are the limit at
  exactly -100,000 and +100,000, from the option's "such as -100,000 or +100,000", and how
  it applies to an import and to the bets in the log already.
- **A quote mark left open.** In a CSV file, a cell that starts with a quote mark goes on to
  the next one, over line ends too. So one typed at the start of a note and not closed would
  take the bets after it into the note. The log, its history and a file to import are refused
  then, with the line and the column where it opens: "line 3: notes: the quote mark that
  opens here is not closed. Close it at the end of the cell, or take it out". They are also
  refused when a quote mark further down closes it, which shows where text follows that one,
  or where a line of the cell is a row of the file. What a spreadsheet writes is read as it
  is, such as a note with commas, quote marks or several lines. Only a note of several lines
  with a row of the file on one of them is refused, as it looks the same, and the app does not
  log one. A quote mark closed on the line it opens on can take in only other cells of its own
  bet. That is refused when the bet no longer reads, and is not noticed otherwise.
- **A note or a reason too long to read back.** The log and its history take up to 131,072
  characters in one cell. A longer one is refused as it is entered, and nothing is changed.
- **Settling.** The result is `won`, `lost`, `push`, `void` or `cash_out`. What the bet paid
  is worked out from the odds and any profit boost unless `--payout` gives it, which a
  cash-out needs. The bet counts from now, or from the time `--on` gives, and the answer says
  which, with the year's summary it is in. The log does not know when the book settled it, so
  a bet on a December 31 game settled the next morning goes in the new year. When the game
  started in an earlier year and `--on` was left out, the answer also gives the command that
  moves the bet to that year. A parlay goes by the last of its games
  in the log.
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
  book, so changing the book, the pick or the player clears it (a capital, a stop or an
  accent put right in the player's name does not), and so does changing the
  line of an alternate line, a player's too, whose price is read at your number, or of
  any other prop, read at the line nearest yours. It can be read again until the game
  kicks off, unless the bet is now at Fanatics, where no prices are read. A main spread's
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
  later price replaces the earlier one. If your book then shows your side at two prices in one
  market, nothing says which is the close, so neither is taken, the reason is given and an
  earlier price stays. The report then shows how often your price beat the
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

  A bet that gets no closing price, such as a same-game parlay, an SGP+, a bet on the first
  half or one at Fanatics, has its kickoffs kept up in the same way, and the watch says that
  no price is read for it. That keeps it under its game in
  [`exposure`](Fantasy-Football#exposure), which finds a game by
  its teams and its day. It works for a bet, or a parlay's legs, matched to a game: one in
  your own words keeps the day you gave.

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
  The player is found whichever way your log and the book write the name, unless it could be
  a father's or a son's and the game has both. Once no book prices one of the two any more, his
  name is taken for the other's.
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
  again. A name with another suffix is another player there, such as a father and a son, so the
  same leg on "Pat Shooter" and on "Pat Shooter Jr." is two legs.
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

What the rules leave is worked out to the cent. A stake of exactly that is within them, and
one a cent higher is over. A win logged without its payout counts at its odds, which seldom
come to whole cents, so each such win is rounded down to the cent here. The total of your
settled bets can then be up to a cent lower for each of them than in `bets report`. Settling
a bet with `--payout` counts what the book really paid.

### Backups

`sportstools backup` puts the bet log and its history, the promotions and the bankroll rules
in one archive, `sportstools-YYYYMMDD-HHMM.tar.gz`, named for the time in UTC it was made,
and deletes the archives older than 7 days (`--keep DAYS`), except the newest. One that cannot
be deleted, as when another program has it open on Windows, is named in a warning, and the
backup is made all the same. A file you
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

Each run is also kept for the [web app](Web-App#web-app)'s Backtest page, which shows the last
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
each whether it prices the whole field, part of it or none of it, with FanDuel,
DraftKings and BetMGM first. It recommends nothing. `--refresh` reads again instead of
reusing prices from the last ten minutes.

### Checking the estimate for a line with one side

`sportstools check-estimate` measures the estimate that [Promotions](#promotions) make for
a line a book shows with one side. It reads games that have not kicked off, in kickoff
order, each for one player prop market and its alternate lines, taking the markets in
turn. Wherever one book shows a line with one side and another book prices the same line
in full, it sets the estimate against the other books' fair chance, and prints the miss
by how far the line's price is from the book's line in full, inside the limit in use and
outside it, beside what taking nothing out of the price would miss and how far books that
price a line in full differ from each other. A book's line is counted once, from the first of
its two markets that gives an estimate. A player two books spell differently is one player here,
as in the reports.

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
