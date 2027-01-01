import { useSyncExternalStore } from "react";

// The app's pages live after the # in the address, so the service only ever serves one
// file and a reload or a home-screen launch lands on the same page. A week other than
// this one rides along as "?week=14", after the page: "#/leagues/8001/waivers?week=14".
// A trade's players ride along by Sleeper id and its rookie picks by their own:
// "#/leagues/8001/trade?give=101&get=pick-2027-1-5". How many of a league's most valuable
// players to list, or of the players still there in a draft, rides along as a number: "?top=40".
// The sport the smart bets are of rides along by its key: "#/smart-bets?sport=basketball_nba".

export type BetsTab = "log" | "bankroll" | "year";

export type LeagueTab = "lineup" | "matchup" | "waivers" | "playoffs" | "trade" | "values";

/** What a trade names, players by Sleeper id and rookie picks by their own: yours to give, and
 * another team's to get. */
export interface Picks {
  give: string[];
  get: string[];
}

/** The reviews that look at a whole season, beside the lineups. */
export const ROSTER_TABS = ["draft", "trades", "waivers"] as const;
export type RosterTab = (typeof ROSTER_TABS)[number];
export type ReviewTab = "lineups" | RosterTab;

export type Route =
  | { page: "dashboard"; week?: number }
  | { page: "alerts"; week?: number }
  // The week is the one the notification that was tapped is of. The page is always this week's.
  | { page: "digest"; week?: number }
  | {
      page: "league";
      leagueId: string;
      tab: LeagueTab;
      week?: number;
      picks?: Picks;
      top?: number;
    }
  | { page: "exposure"; week?: number }
  | { page: "draft"; top?: number }
  | { page: "review"; tab: ReviewTab; season?: number; week?: number; league?: string }
  | { page: "promos" }
  | { page: "smart-bets"; sport?: string }
  | { page: "check-price" }
  | { page: "bets"; tab: BetsTab; year?: number }
  | { page: "backtest" }
  | { page: "settings" }
  | { page: "unknown" };

const FIRST_WEEK = 1;
const LAST_WEEK = 18;

/** The parts of an address's path, or null when one is not a well-formed escape. */
function decode(path: string): string[] | null {
  try {
    return path
      .split("/")
      .filter((part) => part !== "")
      .map((part) => decodeURIComponent(part));
  } catch {
    // decodeURIComponent throws on a stray %, as in "#/leagues/100%". The address stays
    // after a reload, so a throw here would leave the app blank for good.
    return null;
  }
}

/** The week an address asks for. Anything but a whole week of the season is ignored. */
function weekIn(query: string): number | undefined {
  const text = new URLSearchParams(query).get("week");
  if (text === null || !/^\d{1,2}$/.test(text)) return undefined;
  const week = Number(text);
  return week >= FIRST_WEEK && week <= LAST_WEEK ? week : undefined;
}

// More players and rookie picks than a trade is made of, so a longer list is not an address the
// app made.
const MOST_PICKS = 60;

/** The players and rookie picks an address names for one side of a trade, by id. */
function playersIn(query: string, side: keyof Picks): string[] {
  const found = new URLSearchParams(query).getAll(side).filter((id) => /^[\w-]{1,64}$/.test(id));
  return found.slice(0, MOST_PICKS);
}

// As many of a league's most valuable players as the service lists.
const MOST_LISTED = 1000;

/** How many of a league's most valuable players, or of the players still there in a draft, an
 * address asks for: a whole number. */
function topIn(query: string): number | undefined {
  const text = new URLSearchParams(query).get("top");
  if (text === null || !/^\d{1,4}$/.test(text)) return undefined;
  const top = Number(text);
  return top >= 1 && top <= MOST_LISTED ? top : undefined;
}

/** The season an address asks for: four digits, or nothing. */
function seasonIn(query: string): number | undefined {
  const text = new URLSearchParams(query).get("season");
  return text !== null && /^\d{4}$/.test(text) ? Number(text) : undefined;
}

/**
 * The league an address asks the lineups' review for: a league id, or nothing. One that is
 * not the user's in the season is the service's to set aside, for the season's first.
 */
function leagueIn(query: string): string | undefined {
  const text = new URLSearchParams(query).get("league");
  return text !== null && /^[\w-]{1,64}$/.test(text) ? text : undefined;
}

/**
 * The sport an address asks the smart bets for: a sport's key, or nothing. One the page does
 * not read is the service's to refuse, in its own words.
 */
function sportIn(query: string): string | undefined {
  const text = new URLSearchParams(query).get("sport");
  return text !== null && /^\w{1,64}$/.test(text) ? text : undefined;
}

/** The review's tabs: only the lineups are reviewed a week at a time, and a league alone. */
function review(parts: string[], query: string, week: number | undefined): Route {
  const [, second] = parts;
  const season = seasonIn(query);
  if (parts.length === 1) {
    return { page: "review", tab: "lineups", season, week, league: leagueIn(query) };
  }
  const tab = ROSTER_TABS.find((name) => name === second);
  if (parts.length === 2 && tab !== undefined) return { page: "review", tab, season };
  return { page: "unknown" };
}

function bets(parts: string[]): Route {
  const [, second, third] = parts;
  if (parts.length === 1) return { page: "bets", tab: "log" };
  if (second === "bankroll" && parts.length === 2) return { page: "bets", tab: "bankroll" };
  if (second === "year") {
    if (parts.length === 2) return { page: "bets", tab: "year" };
    if (parts.length === 3 && third !== undefined && /^\d{4}$/.test(third)) {
      return { page: "bets", tab: "year", year: Number(third) };
    }
  }
  return { page: "unknown" };
}

// A Map, so that a name every object has, such as "constructor", is not taken for a page.
const PLAIN = new Map<string, Route>([
  ["promos", { page: "promos" }],
  ["check-price", { page: "check-price" }],
  ["backtest", { page: "backtest" }],
  ["settings", { page: "settings" }],
]);

export function parse(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?", 2);
  const parts = decode(path);
  if (parts === null) return { page: "unknown" };
  const [first, second, third] = parts;
  const week = weekIn(query);
  if (first === undefined) return { page: "dashboard", week };
  if (first === "leagues" && second !== undefined) {
    if (parts.length === 2) return { page: "league", leagueId: second, tab: "lineup", week };
    if (
      parts.length === 3 &&
      (third === "matchup" || third === "waivers" || third === "playoffs")
    ) {
      return { page: "league", leagueId: second, tab: third, week };
    }
    if (parts.length === 3 && third === "trade") {
      const picks = { give: playersIn(query, "give"), get: playersIn(query, "get") };
      return { page: "league", leagueId: second, tab: "trade", week, picks };
    }
    if (parts.length === 3 && third === "values") {
      return { page: "league", leagueId: second, tab: "values", week, top: topIn(query) };
    }
    return { page: "unknown" };
  }
  if (first === "alerts" || first === "digest" || first === "exposure") {
    return parts.length === 1 ? { page: first, week } : { page: "unknown" };
  }
  if (first === "draft") {
    return parts.length === 1 ? { page: "draft", top: topIn(query) } : { page: "unknown" };
  }
  if (first === "smart-bets") {
    return parts.length === 1
      ? { page: "smart-bets", sport: sportIn(query) }
      : { page: "unknown" };
  }
  if (first === "bets") return bets(parts);
  if (first === "review") return review(parts, query, week);
  return (parts.length === 1 ? PLAIN.get(first) : undefined) ?? { page: "unknown" };
}

function withWeek(week: number | undefined): string {
  return week === undefined ? "" : `?week=${String(week)}`;
}

function withSeason(season: number | undefined): string {
  return season === undefined ? "" : `?season=${String(season)}`;
}

export const links = {
  dashboard: (week?: number) => `#/${withWeek(week)}`,
  alerts: (week?: number) => `#/alerts${withWeek(week)}`,
  digest: "#/digest",
  lineup: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}${withWeek(week)}`,
  waivers: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/waivers${withWeek(week)}`,
  matchup: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/matchup${withWeek(week)}`,
  // The playoffs are always from this week. A week chosen on another tab rides along, so
  // going back to that tab keeps it.
  playoffs: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/playoffs${withWeek(week)}`,
  // The players and rookie picks a trade names ride along, so a reload or a shared link shows the trade.
  trade: (leagueId: string, week?: number, picks: Picks = { give: [], get: [] }) => {
    const query = new URLSearchParams();
    if (week !== undefined) query.set("week", String(week));
    for (const id of picks.give) query.append("give", id);
    for (const id of picks.get) query.append("get", id);
    const text = query.toString();
    const base = `#/leagues/${encodeURIComponent(leagueId)}/trade`;
    return text === "" ? base : `${base}?${text}`;
  },
  // How many of the league's most valuable players to list rides along, so a reload keeps
  // the ones shown.
  values: (leagueId: string, week?: number, top?: number) => {
    const query = new URLSearchParams();
    if (week !== undefined) query.set("week", String(week));
    if (top !== undefined) query.set("top", String(top));
    const text = query.toString();
    const base = `#/leagues/${encodeURIComponent(leagueId)}/values`;
    return text === "" ? base : `${base}?${text}`;
  },
  exposure: (week?: number) => `#/exposure${withWeek(week)}`,
  // How many of the players still there to list in each draft rides along, so a reload keeps
  // the ones shown.
  draft: (top?: number) => (top === undefined ? "#/draft" : `#/draft?top=${String(top)}`),
  // The latest season, every finished week of it and its first league, when none is given.
  review: (season?: number, week?: number, league?: string) => {
    const query = new URLSearchParams();
    if (season !== undefined) query.set("season", String(season));
    if (week !== undefined) query.set("week", String(week));
    if (league !== undefined) query.set("league", league);
    const text = query.toString();
    return text === "" ? "#/review" : `#/review?${text}`;
  },
  reviewDraft: (season?: number) => `#/review/draft${withSeason(season)}`,
  reviewTrades: (season?: number) => `#/review/trades${withSeason(season)}`,
  reviewWaivers: (season?: number) => `#/review/waivers${withSeason(season)}`,
  promos: "#/promos",
  // The sport rides along, so a reload stays on it. None is the one the page opens on.
  smartBets: (sport?: string) =>
    sport === undefined ? "#/smart-bets" : `#/smart-bets?sport=${encodeURIComponent(sport)}`,
  checkPrice: "#/check-price",
  bets: "#/bets",
  bankroll: "#/bets/bankroll",
  year: (year?: number) => (year === undefined ? "#/bets/year" : `#/bets/year/${String(year)}`),
  backtest: "#/backtest",
  settings: "#/settings",
};

/** Go to another page of the app, as following a link does. */
export function go(link: string): void {
  window.location.hash = link;
}

function subscribe(changed: () => void): () => void {
  window.addEventListener("hashchange", changed);
  return () => {
    window.removeEventListener("hashchange", changed);
  };
}

/** The address after the #, which changes as links are followed. */
export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}
