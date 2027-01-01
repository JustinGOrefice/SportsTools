import type { ReactNode } from "react";

import { ApiError } from "./api";
import type { Book, LogBook } from "./types";

// What the forms that write to the owner's files share: the Add a bet form and the form
// under each open bet on the Bets page, and the Add a promotion form on the Promotions
// page. Each only gathers what was typed: the service checks every value and says, in the
// engine's words, what was done or why it was not.

/** What to show for a request that failed: the service's words, when it gave any. */
export function failure(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/** Whether a form's answer was lost, so that the service may have done what it asked. */
export function wasLost(error: unknown): boolean {
  return error instanceof ApiError && error.lostAt !== null;
}

/** A value typed, or undefined when the box was left empty, so the service's default holds. */
export function words(text: string): string | undefined {
  const typed = text.trim();
  return typed === "" ? undefined : typed;
}

/**
 * A figure typed, such as +180 or -6.5. One that is not a number goes as typed, so the
 * service says what is wrong with it.
 */
export function figure(text: string): number | string | undefined {
  const typed = words(text);
  if (typed === undefined) return undefined;
  const value = Number(typed);
  return Number.isFinite(value) ? value : typed;
}

/**
 * A day and a time of day joined as the service reads them, such as 2026-12-13T13:00. A day
 * alone goes alone, and the service reads it as the value it is for reads a day. A time with
 * no day goes as typed, so the service says what is missing.
 */
export function moment(day: string, time: string): string | undefined {
  const parts = [words(day), words(time)].filter((part) => part !== undefined);
  return parts.length === 0 ? undefined : parts.join("T");
}

/** Words typed with commas between them, such as Chiefs, Bills. Undefined for none. */
export function list(text: string): string[] | undefined {
  const items = text
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part !== "");
  return items.length === 0 ? undefined : items;
}

/** The sports a game can be in, each by the odds provider's name for it. */
export const SPORTS: [string, string][] = [
  ["americanfootball_nfl", "NFL"],
  ["americanfootball_ncaaf", "College football"],
  ["basketball_nba", "NBA"],
  ["basketball_ncaab", "College basketball"],
  ["icehockey_nhl", "NHL"],
  ["baseball_mlb", "MLB"],
];

/**
 * The books a promotion can be at, as the engine's OWNER_BOOKS and BOOK_NAMES have them, which
 * a test in tests/api/test_bet_log.py holds this list and the next to.
 */
export const BOOKS: [Book, string][] = [
  ["fanduel", "FanDuel"],
  ["draftkings", "DraftKings"],
  ["betmgm", "BetMGM"],
];

/** The books a bet can be logged at, as the engine's LOG_BOOKS has them. */
export const LOG_BOOKS: [LogBook, string][] = [...BOOKS, ["fanatics", "Fanatics"]];

/** The list a form picks the book from, among the `books` it takes. */
export function BookSelect<Key extends LogBook>({
  id,
  books,
  value,
  onPick,
}: {
  id: string;
  books: [Key, string][];
  value: Key;
  onPick: (book: Key) => void;
}) {
  return (
    <select
      id={id}
      value={value}
      onChange={(event) => {
        const picked = books.find(([key]) => key === event.target.value);
        if (picked !== undefined) onPick(picked[0]);
      }}
    >
      {books.map(([key, name]) => (
        <option key={key} value={key}>
          {name}
        </option>
      ))}
    </select>
  );
}

/** A box with its label, and a hint under the label that the box can point to. */
export function Field({
  id,
  label,
  hint,
  children,
}: {
  id: string;
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint !== undefined && (
        <span className="soft" id={`${id}-hint`}>
          {hint}
        </span>
      )}
      {children}
    </div>
  );
}
