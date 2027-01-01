// Reads from the service. Every address is under /api on the app's own origin.

import type { KeptLeagues, ReviewLink } from "./types";

export class ApiError extends Error {
  readonly status: number;
  /** Where to look back instead, when the week asked for is over. */
  readonly review: ReviewLink | null;
  /** The dynasty leagues whose values and trades go on, when a season is over. */
  readonly kept: KeptLeagues | null;

  constructor(
    status: number,
    message: string,
    review: ReviewLink | null = null,
    kept: KeptLeagues | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.review = review;
    this.kept = kept;
  }
}

/** The names the service's own computer reaches it by, as LOCAL_HOSTS in api/app.py lists them. */
const LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"];

/**
 * Whether an address is that of a computer on the same network: a number, as the certificate
 * for a phone is made for, or a name that no public site has.
 */
function onSameNetwork(host: string): boolean {
  return /^[\d.]+$/.test(host) || !host.includes(".") || host.endsWith(".local");
}

/**
 * What to do when a request got no answer. The browser does not say why: no signal, a service
 * that is stopped and a certificate that is refused all look the same. So this goes by the
 * address the app was opened at, and says what to check there, the likeliest first. Only
 * `online` tells more: a browser that says it is offline has no connection.
 */
export function unreachable(host: string, online: boolean): string {
  if (LOCAL_HOSTS.includes(host)) {
    return "The service cannot be reached. Start it with `uv run sportstools serve` and try again.";
  }
  if (!online) {
    return "The service cannot be reached: this device seems to be offline. Connect it and try again.";
  }
  if (onSameNetwork(host)) {
    return "The service cannot be reached. Check that this device is on the same network as the computer the service runs on, and that the service is running there. If both are so, its certificate may have run out.";
  }
  return "The service cannot be reached. Check this device's connection, then wait a minute and try again. If that does not help, check that this device's certificate is installed and has not run out.";
}

/**
 * What a proxy in front of the service answers, in words of its own or none, while the service
 * does not. The connection and the certificate are good then, as the proxy was reached.
 */
const FROM_PROXY = [502, 503, 504];
const NOT_ANSWERING =
  "The server was reached, but the service on it is not answering. It may be starting again, as after an update: wait a minute and try again.";

/** Where the app logs in. A wrong password there is the login page's to show. */
const LOGIN = "/api/login";

/**
 * The event the app hears when the service asks for its password: a request found this
 * device without a session, or the app has just logged out. Its detail is what the login
 * page says, in the service's words.
 */
export const LOGGED_OUT = "sportstools:logged-out";

/** Tell the app to show the login page, saying `text`. */
export function loggedOut(text: string): void {
  window.dispatchEvent(new CustomEvent<string>(LOGGED_OUT, { detail: text }));
}

/**
 * What goes after the ? in an address. A value that is undefined is left out, and a list
 * goes once for each item in it, as "give=101&give=102".
 */
export type Params = Record<string, string | number | boolean | string[] | undefined>;

/** An address with its query. The path may carry a query already, which is kept. */
export function address(path: string, params: Params = {}): string {
  const [base = "", existing = ""] = path.split("?", 2);
  const query = new URLSearchParams(existing);
  for (const [name, value] of Object.entries(params)) {
    if (Array.isArray(value)) {
      query.delete(name);
      for (const item of value) query.append(name, item);
    } else if (value !== undefined) {
      query.set(name, String(value));
    }
  }
  const text = query.toString();
  return text === "" ? base : `${base}?${text}`;
}

function isReviewLink(value: unknown): value is ReviewLink {
  return (
    typeof value === "object" &&
    value !== null &&
    "season" in value &&
    typeof value.season === "number" &&
    "week" in value &&
    (value.week === null || typeof value.week === "number") &&
    "text" in value &&
    typeof value.text === "string"
  );
}

function isNamedLeague(value: unknown): boolean {
  return (
    typeof value === "object" &&
    value !== null &&
    "league_id" in value &&
    typeof value.league_id === "string" &&
    "name" in value &&
    typeof value.name === "string"
  );
}

function isKeptLeagues(value: unknown): value is KeptLeagues {
  return (
    typeof value === "object" &&
    value !== null &&
    "text" in value &&
    typeof value.text === "string" &&
    "leagues" in value &&
    Array.isArray(value.leagues) &&
    value.leagues.every(isNamedLeague)
  );
}

/** The error the service answered with, in its words, or what to do when it was not the service. */
async function refusal(response: Response): Promise<ApiError> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      if (typeof body.detail === "string") {
        const review = "review" in body && isReviewLink(body.review) ? body.review : null;
        const kept = "kept" in body && isKeptLeagues(body.kept) ? body.kept : null;
        return new ApiError(response.status, body.detail, review, kept);
      }
    }
  } catch {
    // Not JSON: fall through to the status.
  }
  const message = FROM_PROXY.includes(response.status)
    ? NOT_ANSWERING
    : `The service answered with an error (HTTP ${String(response.status)}).`;
  return new ApiError(response.status, message);
}

/** The error for a request that got no answer, or only a part of one. */
function notReached(): ApiError {
  return new ApiError(0, unreachable(window.location.hostname, navigator.onLine));
}

async function ask<T>(to: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(to, init);
  } catch {
    throw notReached();
  }
  if (!response.ok) {
    const error = await refusal(response);
    if (response.status === 401 && to !== LOGIN) loggedOut(error.message);
    throw error;
  }
  let body: string;
  try {
    body = await response.text();
  } catch (error) {
    // The service has done what a POST asked by now, so that is not told to try again.
    if (init.method === "POST") throw error;
    throw notReached();
  }
  return JSON.parse(body) as T;
}

/**
 * Fetch a report. `refresh: true` in the params asks the service to read the leagues
 * from Sleeper again, and `week` asks for another week.
 */
export function get<T>(path: string, params: Params = {}): Promise<T> {
  return ask<T>(address(path, params), { headers: { Accept: "application/json" } });
}

/**
 * Ask the service to do something: log in or out, read prices, which spends credits of The
 * Odds API, run the backtest, log a bet, match one to its game, name a prop's player, settle
 * one or change its result, correct one, remove one, read the closing prices due, add a
 * promotion or take one out, or turn this device's notifications on or off or test them. One
 * only asks: whether the service has this device, whose address belongs in no log, as one in a
 * GET would be. The details, such as the password or the bet, go as JSON in `body`. The service
 * refuses a POST without this header, and a page on another site cannot send it, so no other
 * website can set one off through this browser.
 */
export function post<T>(path: string, body?: unknown): Promise<T> {
  const headers = { Accept: "application/json", "X-SportsTools": "1" };
  if (body === undefined) return ask<T>(path, { method: "POST", headers });
  return ask<T>(path, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const paths = {
  overview: "/api/overview",
  alerts: "/api/alerts",
  digest: "/api/digest",
  settings: "/api/settings",
  notice: "/api/notice",
  login: LOGIN,
  logout: "/api/logout",
  pushDevices: "/api/push/devices",
  pushRemove: "/api/push/devices/remove",
  pushCheck: "/api/push/devices/check",
  pushTest: "/api/push/test",
  lineup: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/lineup`,
  waivers: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/waivers`,
  matchup: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/matchup`,
  playoffs: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/playoffs`,
  trade: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/trade`,
  values: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/values`,
  exposure: "/api/exposure",
  draft: "/api/draft",
  review: "/api/review",
  reviewDraft: "/api/review/draft",
  reviewTrades: "/api/review/trades",
  reviewWaivers: "/api/review/waivers",
  promos: "/api/promos",
  promoRemove: "/api/promos/remove",
  promoPrices: "/api/promos/prices",
  promoSameGame: "/api/promos/same-game",
  promoSameGameLog: "/api/promos/same-game/log",
  promoLog: "/api/promos/log",
  smartBets: "/api/smart-bets",
  smartBetPrices: "/api/smart-bets/prices",
  smartBetLog: "/api/smart-bets/log",
  bets: "/api/bets",
  link: (betId: number) => `/api/bets/${String(betId)}/link`,
  leg: (betId: number) => `/api/bets/${String(betId)}/leg`,
  player: (betId: number) => `/api/bets/${String(betId)}/player`,
  close: "/api/bets/close",
  settle: (betId: number) => `/api/bets/${String(betId)}/settle`,
  edit: (betId: number) => `/api/bets/${String(betId)}/edit`,
  remove: (betId: number) => `/api/bets/${String(betId)}/remove`,
  bankroll: "/api/bets/bankroll",
  summary: "/api/bets/summary",
  backtest: "/api/backtest",
  backtestRun: "/api/backtest/run",
};
