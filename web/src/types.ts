// The shapes the service answers in. They mirror src/sportstools/api/schemas.py.

export interface Player {
  player_id: string;
  name: string;
  position: string | null;
  team: string | null;
  injury_status: string | null;
  /** Expected fantasy points under the league's scoring, and one standard deviation. */
  points: number | null;
  spread: number | null;
  /** "@DAL" away, "DAL" at home, "bye" on a bye, "" when there is no game. */
  game: string;
  kickoff: string | null;
  bye: boolean;
}

export interface Call {
  slot: string;
  player: Player | null;
  was: Player | null;
  alternative: Player | null;
  confidence: number | null;
  confidence_text: string;
  coin_flip: boolean;
  changed: boolean;
  locked: boolean;
  reasons: string[];
}

export interface BenchCall {
  player: Player;
  instead_of: Player | null;
  chance: number | null;
  verdict: string;
  coin_flip: boolean;
  reasons: string[];
}

export interface Change {
  text: string;
  // Starters who change slot to make room for it. They start either way.
  room: string[];
}

export interface Lineup {
  current_points: number;
  recommended_points: number;
  gain: number;
  summary: string;
  changes: Change[];
  calls: Call[];
  bench: BenchCall[];
}

export interface League {
  league_id: string;
  name: string;
  season: string;
  team_name: string | null;
  record: string | null;
}

export interface TeamSummary {
  league: League;
  /** Null when there are no start/sit calls, and `skipped` says why. */
  summary: string | null;
  /**
   * Why there are no calls, in the engine's words: the league's season is over, Sleeper lists no
   * game for the team in a playoff week, the user has no team or the team has no players.
   */
  skipped: string | null;
  recommended_points: number | null;
  changes: number;
  coin_flips: number;
  /** How many alerts its lineup has as it is set. 0 when it was not checked. */
  alerts: number;
}

/** The dynasty leagues with no week to look at between seasons, whose values and trades count
 * the seasons to come, in the service's words. */
export interface KeptLeagues {
  text: string;
  leagues: { league_id: string; name: string }[];
}

export interface Overview {
  user: string;
  season: number;
  /** The week shown, the season's weeks that have games, and the week it is now. */
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  teams: TeamSummary[];
  /** Before a season begins, the dynasty leagues not renewed for it yet. Null without any. */
  kept: KeptLeagues | null;
  /** What to say of the figures while nflverse has no statistics of the season yet. */
  notes: string[];
}

export interface LineupPage {
  league: League;
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  /** Null when there are no start/sit calls, and `skipped` says why, as on `TeamSummary`. */
  lineup: Lineup | null;
  skipped: string | null;
  notes: string[];
  /** How old the injury statuses and the projections' data are, in the engine's words. */
  data_age: string[];
  /** Whether the injury statuses cannot be shown as current, so `data_age` warns. */
  stale: boolean;
  statuses_as_of: string | null;
  projections_as_of: string | null;
}

export interface Target {
  player: Player;
  drop: Player | null;
  gain: number;
  chance: number;
  chance_text: string;
  later: number;
  stash: boolean;
  verdict: string;
  trending: boolean;
  reasons: string[];
}

export interface Watched {
  player: Player;
  note: string;
}

export interface Waivers {
  heading: string;
  intro: string;
  targets: Target[];
  no_move: string | null;
  /** What the targets leave out, or count, in a keeper or dynasty league, or in a league that
   * cuts a team each week how its later weeks count. */
  keeper_note: string | null;
  watched: Watched[];
}

export interface WaiversPage {
  league: League;
  season: number;
  /** Null between seasons, in a league with no week to look at. */
  week: number | null;
  weeks: number[];
  current_week: number | null;
  waivers: Waivers | null;
  notes: string[];
}

/** A player a trade can give or get, named as the reports name him. */
export interface TradePlayer {
  player_id: string;
  text: string;
}

/** A rookie pick a dynasty league's trade can give or get, named as `sportstools trade` names it. */
export interface TradePick {
  pick_id: string;
  text: string;
}

/** Another team in the league, with the players and rookie picks a trade can get from it. */
export interface TradeTeam {
  roster_id: number;
  name: string;
  players: TradePlayer[];
  /** Empty outside a dynasty league. */
  picks: TradePick[];
}

/** What a trade does for one team: in figures, then week by week, with drops and pickups. */
export interface TradeSide {
  heading: string;
  lines: string[];
}

/** A trade's worth to both teams in it, as `sportstools trade` prints it. */
export interface Trade {
  /** Who the trade is with and over which weeks, who changes hands, which weeks count nothing for
   * a team, and in a league that cuts a team each week how each team's later weeks count. */
  lead: string[];
  /** Whether it is worth making for you, and why. */
  verdict: string;
  yours: TradeSide;
  theirs: TradeSide;
  values_title: string;
  values: Table;
  values_lines: string[];
}

export interface TradePage {
  league: League;
  season: number;
  /** The week shown and the week it is now. Null, with no week to pick, once the regular
   * season is over, when a dynasty league's trade counts the seasons to come. */
  week: number | null;
  weeks: number[];
  current_week: number | null;
  /** Which seasons a trade counts, once no week of the league's season is left that counts for
   * your team. Null before. */
  counted: string | null;
  /** Your players, any of whom a trade can give. Null when you have no team in the league. */
  yours: TradePlayer[] | null;
  /** Your rookie picks, which a trade can give too. Empty outside a dynasty league. */
  your_picks: TradePick[];
  /** Every other team in the league that has a player or a rookie pick. */
  teams: TradeTeam[];
  /** Why some of a dynasty league's rookie picks, or all of them, are not listed. */
  missing_picks: string[];
  /** What the address asks about: players by Sleeper id, and picks by their own. */
  give: string[];
  get: string[];
  /** Null when no trade is asked about, or when it cannot be looked at and `refused` says why. */
  trade: Trade | null;
  refused: string | null;
  notes: string[];
}

/** Your rookie picks in a dynasty league, as `sportstools values` lists them. */
export interface RookiePicks {
  title: string;
  /** Null when you have none with a value. */
  table: Table | null;
  /** What they are worth in all, and why any have no value. */
  lines: string[];
}

/** A league's player values, as `sportstools values` lists them. */
export interface Values {
  /** Which weeks and seasons they cover and how many teams the league has, which weeks left count
   * nothing for your team, the replacement player at each position, and in a league that cuts a
   * team each week how its later weeks count. */
  lead: string[];
  yours_title: string;
  /** Your players that have a value. */
  yours: Table;
  /** How many of your players have none. Null when all have one. */
  unvalued: string | null;
  /** Your rookie picks. Null outside a dynasty league. */
  picks: RookiePicks | null;
  best_title: string;
  /** The league's most valuable players, with who has each. */
  best: Table;
  /** How many players in the league have a value, of whom `best` lists the first. */
  valued: number;
}

export interface ValuesPage {
  league: League;
  season: number;
  /** The week shown and the week it is now, null once the season is over, as on `TradePage`. */
  week: number | null;
  weeks: number[];
  current_week: number | null;
  /** How many of the league's most valuable players the address asks for. */
  top: number;
  /** Null when you have no team in the league, or nothing is left to count for it: `skipped` says
   * so. */
  values: Values | null;
  skipped: string | null;
  notes: string[];
}

/** One draft as it stands, as `sportstools draft` shows it. */
export interface Draft {
  draft_id: string;
  /** Which draft it is, where it stands and how many of its picks are made. */
  status: string;
  /** Whose pick it is and when your next one is. Empty once the draft is over. */
  clock: string[];
  /** Whether the pick being made now is yours. */
  on_the_clock: boolean;
  /** Your picks so far in order, and the picks made last, the latest first. */
  yours_title: string;
  yours: string[];
  latest_title: string;
  latest: string[];
  best_title: string;
  /** The best players still there. Null once the draft is over, or with nobody valued left. */
  best: Table | null;
  /** That nobody valued is left, and how many rookies have no value. */
  left_out: string[];
  /** How many players with a value are still there, of whom `best` lists the first. */
  valued: number;
}

/** A league's drafts that are not over. */
export interface LeagueDrafts {
  league: League;
  /** Why nothing is followed in the league. Null when a draft is, or `unordered` names one. */
  reason: string | null;
  /** What the values the players are ranked by cover. */
  lead: string[];
  drafts: Draft[];
  /** The drafts whose picks go in no set order, which are not followed. */
  unordered: string[];
}

export interface DraftPage {
  /** How many of the players still there the address asks for, in each draft. */
  top: number;
  /** When the drafts were read from Sleeper, in words. */
  read: string;
  /** Whether the page goes on reading them, in words. */
  following: string;
  /** After how many seconds to read them again. Null once no draft is left to follow. */
  again: number | null;
  leagues: LeagueDrafts[];
  notes: string[];
}

/** One starting slot in a matchup, and the points it counts for. */
export interface Starter {
  slot: string;
  /** Null when the slot is empty. */
  player: Player | null;
  /**
   * The points the slot counts for, and one standard deviation around them. The spread is
   * null when nothing about them is left to chance: a game over, or a starter who will not
   * score.
   */
  points: number;
  spread: number | null;
  /** Such as "scored", "bye" or "4.2 so far, game on". Empty when the points are the projection. */
  label: string;
}

export interface Side {
  team_name: string;
  /** The title the command line gives this team's starters. */
  title: string;
  points: number;
  spread: number;
  starters: Starter[];
}

export interface Matchup {
  opponent: string;
  /**
   * The chance to win and the projected scores, as set and with the changes, in words. In a
   * playoff round over two weeks the chance is for the round, with the other week's score.
   */
  headline: string[];
  /** For the round, in a playoff round over two weeks, as is the recommended lineup's. */
  chance: number;
  chance_text: string;
  /** Null, and empty, when the start/sit engine would start the same players. */
  recommended_chance: number | null;
  recommended_chance_text: string;
  changes: Change[];
  /** Whether a riskier or a steadier bench player raises the chance to win, in words. */
  risk: string[];
  mine: Side;
  theirs: Side;
  /** What the figures leave out or rest on, for this matchup. */
  cautions: string[];
}

/** The chance to survive the week's cut, in a league that cuts the lowest score each week. */
export interface Survival {
  /**
   * The chance to survive and the projected score, as set and with the changes, and how many
   * teams are left, in words.
   */
  headline: string[];
  chance: number;
  chance_text: string;
  /** Null, and empty, when the start/sit engine would start the same players. */
  recommended_chance: number | null;
  recommended_chance_text: string;
  changes: Change[];
  /** Whether a riskier or a steadier bench player raises the chance to survive, in words. */
  risk: string[];
  /** The line that leads into the table of teams left. */
  table_lead: string;
  /** Every team left, with its projected score as set and its chance to have the lowest score. */
  table: Table;
  mine: Side;
  /** What the chance leaves out or rests on, for this league. */
  cautions: string[];
}

export interface MatchupPage {
  league: League;
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  /**
   * Null when there is no chance to win to give, and `skipped` says why, or `survival` is given
   * in its place.
   */
  matchup: Matchup | null;
  /**
   * In a league that cuts the lowest score each week, the chance to survive the week's cut, in
   * place of the chance to win. Null otherwise, and when `skipped` says why there is none.
   */
  survival: Survival | null;
  skipped: string | null;
  notes: string[];
}

export interface Playoffs {
  /** The chance to win the title and the next match on the way, or who won it, in words. */
  headline: string[];
  /** The line that leads into the table of teams that can still win the title. */
  table_lead: string;
  /**
   * Each of those teams, with its chance to reach the final and to win it. No rows once the
   * title is decided.
   */
  table: Table;
  /** The line that leads into the bracket. */
  bracket_lead: string;
  /**
   * Each match on the way to the title in words, every team's, with its result, its points
   * so far and its chances. Empty before the playoffs while the bracket can still change.
   */
  bracket: string[];
  /** What the figures rest on, for this league. */
  cautions: string[];
}

export interface Race {
  /**
   * The chance to make the playoffs, and of a bye while one is in reach, and how many teams
   * make it. In a league that cuts the lowest score each week, the chance to be the last team
   * left and to survive the next cut, how many teams are left, and what the chances rest on
   * or leave out.
   */
  headline: string[];
  /** The line that leads into the table of every team. */
  table_lead: string;
  /**
   * Every team, with its record and points and its chances. In a league that cuts the lowest
   * score each week, every team left, with its points and its chances.
   */
  table: Table;
}

export interface PlayoffsPage {
  league: League;
  season: number;
  /** The week the figures are from: always the week it is now. */
  week: number;
  generated: string;
  /**
   * The chance to make the playoffs, while the regular season has games left, or in a league
   * that cuts the lowest score each week the chance to be the last team left. Null, with
   * `race_skipped` null too, once it has none.
   */
  race: Race | null;
  /** Why there is no chance to make the playoffs, when the regular season has games left. */
  race_skipped: string | null;
  /**
   * Null when there is no chance at the title to give, and `skipped` says why. In a league that
   * cuts the lowest score each week, `race` has the chance to be the last team left in its
   * place, or else `skipped` says why there is none, or which team has won the league.
   */
  playoffs: Playoffs | null;
  skipped: string | null;
  notes: string[];
}

/** Whether a device can turn the notifications on, and what the settings page says of them. */
export interface Notifications {
  /**
   * The public half of the service's key, in base64url, which a browser subscribes with.
   * Null when the service has no key, so no device can turn them on and `text` says why.
   */
  key: string | null;
  /**
   * What is sent and when, and how many devices have them on, or why none can. With none on, when
   * the last was dropped, if its push service ended it.
   */
  text: string;
  devices: number;
}

/** Whether the service has this device as one with notifications on. */
export interface KeptDevice {
  on: boolean;
}

/** What the service did for this device, and the notifications as they now stand. */
export interface NotificationsChanged {
  text: string;
  /** Whether this device has them on now. Not after a test that found that they had ended. */
  on: boolean;
  notifications: Notifications;
}

/** What a backup or a watch that runs beside the service last did. */
export interface Service {
  name: string;
  text: string;
  /** Whether it needs a look, as one that has stopped does. `text` says why, and what to do. */
  flagged: boolean;
}

export interface Settings {
  version: string;
  sleeper_username: string | null;
  odds_api_key_set: boolean;
  credits: string[];
  /** Whether the service asks for a password, so the page offers to log out. */
  login_required: boolean;
  /** Until when this device is logged in, or why no password is asked for. */
  login: string;
  notifications: Notifications;
  /** The backups and the watches with a record of what they did, in the order to show. */
  services: Service[];
}

/** What the service says once the app has logged in or out. */
export interface LoginResult {
  text: string;
}

/** What the app says under every page: whose project it is and where to get help. */
export interface Notice {
  lines: string[];
}

/** A line of a report, with the lines the command line indents under it. */
export interface Item {
  text: string;
  items: Item[];
}

/** A part of a report under its own title, as the command line prints it. */
export interface Section {
  title: string;
  items: Item[];
}

/** What rides on each NFL game in a week, across every league and every open bet. */
export interface ExposurePage {
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  heading: string;
  remarks: string[];
  sections: Section[];
  notes: string[];
}

/** A slot in a lineup as it is set that will not score, or may not. */
export interface Alert {
  slot: string;
  /** Whether the slot will score nothing as it stands, rather than only perhaps. */
  certain: boolean;
  message: string;
  /** Who on the bench could take the slot, or why nobody there can. */
  remedy: string;
}

export interface TeamAlerts {
  league: League;
  alerts: Alert[];
  /** What to say before the alerts, such as why the lineup was not checked or that nothing in it
   * needs fixing. Null when they say it all. */
  remark: string | null;
}

/** What needs fixing in each league's lineup as it is set, as `sportstools alerts` says. */
export interface AlertsPage {
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  heading: string;
  teams: TeamAlerts[];
  notes: string[];
}

/** One league's part of the weekly digest. */
export interface DigestLeague {
  league_id: string;
  name: string;
  text: string;
}

/** The weekly digest, whole, as `sportstools digest` prints it. */
export interface DigestPage {
  season: number;
  week: number;
  generated: string;
  /** The notification's title. Null when there is no digest, and `about` says why. */
  title: string | null;
  about: string;
  warnings: string[];
  leagues: DigestLeague[];
  notes: string[];
}

/** Where the page's prices stand. Opening a page never reads prices; only the button does. */
export interface Prices {
  /** Whether the page holds prices. */
  read: boolean;
  /** What to say about them: their age, what a read costs, the credits left. */
  lines: string[];
  /** Whether the button can read prices now: there is a key and something to read. */
  can_read: boolean;
  /** What a read costs, in credits of The Odds API. 0 when recent prices are reused. */
  credits: number;
  /**
   * What each game whose player props are read adds to `credits`, when the games cannot be
   * counted before the read. 0 when `credits` is the whole cost.
   */
  per_game: number;
}

/** A same-game parlay listed under a parlay boost, whose price the owner can check. */
export interface SameGamePair {
  /** Where the promotion it is listed under is in the page's `promotions`. */
  section: number;
  promotion: string;
  /** Its number in the report, from 1. */
  number: number;
  /** The pair as the report names it. */
  pair: string;
  /**
   * The odds provider's id of each game it is on, its own first. They tell two of one name apart,
   * and go back with a price to check or a bet to log.
   */
  games: string[];
  /**
   * Changes when new prices, other terms of its promotion or a game that moved can change what a
   * check of it says. A check carries it too.
   */
  version: string;
  /** That it is in the log already for this promotion, or null when it is not. */
  logged: string | null;
}

/** A bet a report lists, with what the form that logs it starts from. */
export interface ToLog {
  /** The bet in words, without its price. */
  bet: string;
  /** Sent back with the bet, so one no longer listed is not logged. */
  version: string;
  /** The report's odds and stake, each as the text of its box. The stake is "" when it gives none. */
  odds: string;
  stake: string;
  /** What the form says above its boxes. */
  says: string[];
  /** That the bet is in the log already, in place of the form, or null when it is not. */
  logged: string | null;
}

/** A bet recommended for a promotion, to log. */
export interface Play extends ToLog {
  /** Where the promotion it is for is in the page's `promotions`. */
  section: number;
  /** Which of the lines right under that card's first the form goes beneath. */
  line: number;
  promotion: string;
  /** The best play, the hedge, or the bet the hedge is for when that is another one. */
  kind: "play" | "first" | "hedge";
}

/** Why a promotion's play has no form to log it, and where to say so. */
export interface NotLogged {
  section: number;
  line: number;
  text: string;
}

export interface PromosPage {
  heading: string;
  promotions: Item[];
  /** The name of the promotion each of `promotions` is about, in the same order. */
  entered: string[];
  remarks: string[];
  notes: string[];
  prices: Prices;
  /** The same-game parlays whose price can be checked. Empty when there are none. */
  same_game: SameGamePair[];
  /** The bets recommended that can be logged once placed. Empty before prices are read. */
  plays: Play[];
  /** The plays that cannot be logged from the page, and why. */
  not_logged: NotLogged[];
  /**
   * That the bet log could not be read, so none of the bets above is known to be in it, and why.
   * Null when it was read, and when the page has no bet to look for.
   */
  log_unread: string | null;
}

/** What the price typed is worth for a same-game parlay, in the engine's words. */
export interface SameGameCheck {
  lines: Item[];
  worth_taking: boolean;
  /** The `version` of the parlay as it was checked. */
  version: string;
  /**
   * When it is worth taking and not in the log yet, the command that logs it once placed, with
   * the price checked, its stake and what the form says above its boxes.
   */
  log: { text: string; command: string; odds: string; stake: string; says: string[] } | null;
  /** That it is in the log already for this promotion, or null when it is not. */
  logged: string | null;
}

/** A promotion added to the promotions file or taken out of it, in the engine's words. */
export interface PromoChanged {
  lines: Item[];
}

/** A sport the Smart bets page can show: what the service is asked for it by, and its name. */
export interface Sport {
  key: string;
  name: string;
}

export interface SmartBetsPage {
  heading: string;
  /** The sport the page is about, and those to choose from, itself included. */
  sport: string;
  sports: Sport[];
  summary: string[];
  bets: Item[];
  /** What the form under each of `bets` starts from, in the same order. */
  to_log: ToLog[];
  notes: string[];
  prices: Prices;
}

/** A market the Check a price page can check a price in, and the boxes it needs. */
export interface PriceMarket {
  /** The odds provider's name for it. Empty when the form asks for that name. */
  key: string;
  name: string;
  /** The sides to pick from. None when the bet is on the team itself. */
  picks: string[];
  /** Whether the bet has a line, and whether it is on a player. */
  line: boolean;
  player: boolean;
  /** The most a check can cost, in credits of The Odds API. */
  credits: number;
}

export interface PriceSport extends Sport {
  markets: PriceMarket[];
}

export interface CheckPricePage {
  heading: string;
  lines: string[];
  /** Whether a price can be checked: there is a key to read the other books' prices with. */
  can_check: boolean;
  sports: PriceSport[];
  notes: string[];
}

/** A bet on its game, as a check named it, which the form that logs it sends back whole. */
export interface CheckedBet {
  sport: string;
  event_id: string;
  book: LogBook;
  market: string;
  pick: string;
  player: string | null;
  point: number | null;
  /**
   * His name and that of another player whom only a suffix tells from him, where a book lists
   * both, so that a bet on a son is not taken for one in the log on his father.
   */
  namesakes: string[];
  checked: string;
}

/** What a price typed in is worth. */
export interface PriceCheck {
  /** The verdict and the bet spelled out, with the lines under it. */
  answer: Item;
  /** What the form that logs the bet starts from, or null for a price that could not be judged. */
  to_log: (ToLog & { takes: CheckedBet }) | null;
  notes: string[];
}

/**
 * A bet added, matched, given its player, settled, corrected or removed from the page, or the
 * closing prices read there, in the words the command line prints.
 */
export interface BetChanged {
  lines: Item[];
}

/**
 * What the form under an open bet asks for to match it, or a parlay's next leg, to its game,
 * as the service works it out.
 */
export interface Match {
  /** "bet" matches the bet itself, as `bets link` does; "leg" a parlay's next leg, as `bets leg` does. */
  kind: "bet" | "leg";
  /** For a bet: whether it still needs its line, and its player. */
  line: boolean;
  player: boolean;
  /** For a leg: its number, and how many legs the parlay has: null when the form asks for it. */
  leg: number | null;
  legs: number | null;
  /** For a leg: the parlay's sport, which the leg is in unless the form gives it another. */
  sport: string | null;
}

/** How a settled bet ended, as the log has it, which the form that changes its result starts from. */
export interface Settled {
  result: "won" | "lost" | "push" | "void" | "cash_out";
  /**
   * What the book paid back, stake included, when it was given, as a cash-out's always is.
   * null when it is worked out from the odds.
   */
  payout: number | null;
}

/**
 * A book whose prices are read, where a promotion can be valued, by its key. `BOOKS` in
 * forms.tsx has their names.
 */
export type Book = "fanduel" | "draftkings" | "betmgm";

/** A book a bet can be logged at, by its key. `LOG_BOOKS` in forms.tsx has their names. */
export type LogBook = Book | "fanatics";

/**
 * A bet's details as the log has them, each as text for a box of the form that corrects it. A
 * detail the bet does not have is "".
 */
export interface BetDetails {
  book: LogBook;
  pick: string;
  player: string;
  /** The line, such as "-6.5". */
  point: string;
  /** Such as "+150". */
  odds: string;
  /** In dollars, such as "10.00". */
  stake: string;
  /** In percent, such as "50". */
  boost: string;
  /** In dollars, such as "25.00". */
  boost_cap: string;
  bonus_bet: boolean;
  /** When it was placed, Eastern, such as "2026-12-10" and "16:00". */
  placed_day: string;
  placed_time: string;
  note: string;
  /** Whether its market can name a player, and whether it can have a line. */
  takes_player: boolean;
  takes_line: boolean;
  /**
   * What changing the book, the pick, the line or the player does to the closing price read
   * for it, in the service's words, or null when it has none.
   */
  closing: string | null;
}

export interface BetItem {
  id: number;
  /**
   * A short hash of the bet's row in the log, which a form under the bet sends back, so a bet
   * changed after the page loaded is not changed again from it.
   */
  version: string;
  /** Whether the bet is still to be settled. */
  open: boolean;
  /** How it ended, or null while it is open. */
  settled: Settled | null;
  item: Item;
  /** What the form that corrects it starts from. */
  details: BetDetails;
  /** What matching it to its game asks for, or null when there is nothing to match. */
  match: Match | null;
  /**
   * Whether naming its player, as `bets player` does, is what it still needs before it can
   * get a closing price: a prop matched to its game without one.
   */
  name_player: boolean;
}

/**
 * Where the open bets' closing prices stand, and what reading them now would cost. The page
 * reads them only when a button is pressed, since a read costs credits of The Odds API.
 */
export interface Closing {
  /** What is due, and why a read cannot be made or what credits are left. */
  lines: string[];
  /** Whether a read can be made now: there is a key, and a bet or a leg is due. */
  can_read: boolean;
  /**
   * Whether a moneyline, a spread or a total is due, and what reading them costs now, in
   * credits. 0 when the prices kept from the last ten minutes are reused.
   */
  main: boolean;
  credits: number;
  /**
   * Whether a player prop or an alternate line is due, and the most reading them as well adds
   * to `credits`.
   */
  props: boolean;
  prop_credits: number;
}

export interface BetsPage {
  heading: string;
  /** What to say in place of the log, such as that there is none yet. */
  notice: string | null;
  sections: Item[];
  open: string | null;
  /** The closing prices, or null when no open bet can be given one, now or later. */
  closing: Closing | null;
  bets: BetItem[];
  notes: string[];
}

export interface BankrollPage {
  notice: string | null;
  sections: Item[];
  notes: string[];
}

export interface SummaryPage {
  year: number;
  /** The years the log holds bets for. */
  years: number[];
  title: string[];
  sections: Item[];
  remarks: string[];
  notes: string[];
}

/** A table as the engine words it: every cell is already text. */
export interface Table {
  header: string[];
  rows: string[][];
}

/** One band of calls on the calibration chart. The figures are probabilities, 0 to 1. */
export interface BandPoint {
  label: string;
  stated: number;
  right: number;
  margin: number | null;
}

export interface BacktestRun {
  generated: string;
  /** Where it was run from: "the app" or "the command line". */
  source: string;
  title: string;
  setup: string[];
  calls_title: string;
  bands: Table | null;
  chart: BandPoint[];
  chart_note: string;
  scores: string[];
  accuracy_title: string | null;
  accuracy: Table | null;
  accuracy_note: string;
  notes: string[];
  /** The chance to win the made-up teams' matchups. Null in a run kept before they were graded. */
  matchups_title: string | null;
  matchups: Table | null;
  matchup_scores: string[];
  matchups_note: string | null;
}

export interface BacktestPage {
  /** The last run kept, if there is one. */
  run: BacktestRun | null;
  /** Whether the service is running one now. */
  running: boolean;
  how: string[];
}

/** A link to the review of a week that is over, or of a whole season, in the service's words. */
export interface ReviewLink {
  season: number;
  /** Null for the whole of a season that is over. */
  week: number | null;
  text: string;
}

/** The review of one league's lineups, as `sportstools review` prints it. */
export interface TeamReview {
  league: League;
  /** Why there is nothing to review in this league. Null when there is a review. */
  skipped: string | null;
  /** The season in a few sentences, with where the tool's difference comes from under its line. */
  summary: Item[];
  /** Each week's figures, then what the tool and the best lineup would have changed. */
  table: Table;
  weeks: Item[];
}

/** A league of the user's that the review of the lineups can be asked for, by its name. */
export interface LeagueChoice {
  league_id: string;
  name: string;
}

/**
 * The review of the lineups set in one league of a season, with the seasons, the leagues
 * and the weeks to choose from.
 */
export interface ReviewPage {
  season: number;
  /** Every season with leagues of the user's, the latest first. */
  seasons: number[];
  /** The user's leagues in the season, in Sleeper's order. */
  leagues: LeagueChoice[];
  /** The id of the league reviewed: the one asked for, or the season's first. */
  league: string;
  /** The season's finished weeks, any of which can be reviewed alone. */
  finished: number[];
  /** The week reviewed alone, or null for every finished week. */
  week: number | null;
  /** Which weeks are reviewed, empty when none is, and the projections behind the tool. */
  title: string;
  source: string;
  teams: TeamReview[];
  /** Why nothing is reviewed, when no week is finished or the week asked for is not. */
  message: string | null;
  notes: string[];
}

/** A table of a draft, a trade or a waiver move, as `sportstools review` prints it. */
export interface RosterTable {
  /** What the table holds, when a section has more than one: "You got", "You gave up". */
  title: string | null;
  header: string[];
  rows: string[][];
  /** What a mark in the table means, when a row has one. */
  note: string | null;
}

/** One draft, trade or waiver move, or what a league's waiver claims went for. */
export interface RosterSection {
  heading: string;
  /** What it came to, before its tables. */
  lines: string[];
  tables: RosterTable[];
  /** What else it brought, after its tables. */
  after: string[];
}

/** One league's draft, trades or waiver moves. */
export interface RosterTeam {
  league: League;
  /** Why there is nothing to review in this league. Null when there is a review. */
  skipped: string | null;
  /** The league's trades or moves in a few sentences. Each draft has its own. */
  summary: string[];
  sections: RosterSection[];
  /** That a keeper or dynasty league's players can be worth more than this season. */
  closing: string[];
}

/** The review of a season's draft, trades or waiver moves. */
export interface RosterReviewPage {
  season: number;
  /** Every season with leagues of the user's, the latest first. */
  seasons: number[];
  /** The review's title and the weeks it grades on, empty when no week is finished. */
  title: string;
  graded: string;
  teams: RosterTeam[];
  /** Why nothing is reviewed, when no week of the season is finished. */
  message: string | null;
  notes: string[];
}
