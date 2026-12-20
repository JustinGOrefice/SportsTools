import { useState } from "react";
import type { ReactNode, SubmitEvent } from "react";

import { paths, post } from "./api";
import { Outline, Prose } from "./components";
import type { BetChanged } from "./types";

// The forms that add a bet to the log and settle one, as `bets add` and `bets settle` do.
// The service checks every value and says, in the command line's words, what was logged
// or why it was not: these forms only gather what was typed. Where the command line would
// name one of its options, a refusal or the line on a bet's closing price names one of this
// form's boxes by its label, from BET_FORM in src/sportstools/api/reports.py. A label
// renamed here is renamed there too: tests/api/test_bet_log.py fails until it is.

type Sending =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; changed: BetChanged }
  | { status: "error"; message: string };

function failure(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/** A value typed, or undefined when the box was left empty, so the service's default holds. */
function words(text: string): string | undefined {
  const typed = text.trim();
  return typed === "" ? undefined : typed;
}

/**
 * A figure typed, such as +180 or -6.5. One that is not a number goes as typed, so the
 * service says what is wrong with it.
 */
function figure(text: string): number | string | undefined {
  const typed = words(text);
  if (typed === undefined) return undefined;
  const value = Number(typed);
  return Number.isFinite(value) ? value : typed;
}

/**
 * A day and a time of day joined as the service reads them, such as 2026-12-13T13:00. A day
 * alone is the start of it there. A time with no day goes as typed, so the service says what
 * is missing.
 */
function moment(day: string, time: string): string | undefined {
  const parts = [words(day), words(time)].filter((part) => part !== undefined);
  return parts.length === 0 ? undefined : parts.join("T");
}

/** The sports a game can be looked up in, each by the odds provider's name for it. */
const SPORTS: [string, string][] = [
  ["americanfootball_nfl", "NFL"],
  ["americanfootball_ncaaf", "College football"],
  ["basketball_nba", "NBA"],
  ["basketball_ncaab", "College basketball"],
  ["icehockey_nhl", "NHL"],
  ["baseball_mlb", "MLB"],
];

const MARKETS: [string, string][] = [
  ["h2h", "Moneyline"],
  ["spreads", "Spread"],
  ["totals", "Total"],
  ["parlay", "Parlay"],
  ["other", "Player prop or other"],
];

/** The markets a bet has a line in. */
const WITH_A_LINE = new Set(["spreads", "totals", "other"]);

interface Draft {
  book: "fanduel" | "draftkings";
  sport: string;
  /** Whether the game is looked up by a team's name, or given in your own words. */
  lookup: boolean;
  game: string;
  event: string;
  /**
   * When things happened, as a day and a time of day in boxes of their own. One box for
   * both would be a `datetime-local`, whose picker closes Chrome on some Android phones.
   */
  kickoffDay: string;
  kickoffTime: string;
  market: string;
  /** The market's own name, when it is not one of the choices. */
  other: string;
  pick: string;
  player: string;
  point: string;
  legs: string;
  odds: string;
  stake: string;
  boost: string;
  boostCap: string;
  bonusBet: boolean;
  placedDay: string;
  placedTime: string;
  note: string;
}

const EMPTY: Draft = {
  book: "fanduel",
  sport: "americanfootball_nfl",
  lookup: true,
  game: "",
  event: "",
  kickoffDay: "",
  kickoffTime: "",
  market: "h2h",
  other: "",
  pick: "",
  player: "",
  point: "",
  legs: "",
  odds: "",
  stake: "",
  boost: "",
  boostCap: "",
  bonusBet: false,
  placedDay: "",
  placedTime: "",
  note: "",
};

/** The bet as the service takes it, with each field named as `bets add`'s option is. */
function betBody(draft: Draft): Record<string, unknown> {
  const other = draft.market === "other";
  return {
    book: draft.book,
    sport: draft.sport,
    game: draft.lookup ? words(draft.game) : undefined,
    event: draft.lookup ? undefined : words(draft.event),
    kickoff: moment(draft.kickoffDay, draft.kickoffTime),
    market: other ? words(draft.other) : draft.market,
    pick: words(draft.pick),
    player: other ? words(draft.player) : undefined,
    point: WITH_A_LINE.has(draft.market) ? figure(draft.point) : undefined,
    legs: draft.market === "parlay" ? figure(draft.legs) : undefined,
    odds: figure(draft.odds),
    stake: figure(draft.stake),
    boost: figure(draft.boost),
    boost_cap: figure(draft.boostCap),
    bonus_bet: draft.bonusBet,
    placed: moment(draft.placedDay, draft.placedTime),
    note: draft.note.trim(),
  };
}

function Field({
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

/**
 * The form that logs a bet you have placed, as `sportstools bets add` does. A game looked
 * up by a team's name is matched to the odds provider's game, which costs no credits, so the
 * bet can get a closing price. `onAdded` reloads the log once it is in.
 */
export function AddBet({ onAdded }: { onAdded: () => void }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [sending, setSending] = useState<Sending>({ status: "idle" });

  function set<K extends keyof Draft>(name: K, value: Draft[K]) {
    setDraft((now) => ({ ...now, [name]: value }));
  }

  /**
   * A box for one field. It has no placeholder: an example in grey reads as a value already
   * there once the form clears, so examples go in the field's hint, which `hinted` ties to it.
   */
  function text(name: keyof Draft, id: string, extra: { type?: string; hinted?: boolean } = {}) {
    const value = draft[name];
    return (
      <input
        id={id}
        type={extra.type ?? "text"}
        aria-describedby={extra.hinted === true ? `${id}-hint` : undefined}
        autoComplete="off"
        value={typeof value === "string" ? value : ""}
        onChange={(event) => {
          set(name, event.target.value);
        }}
      />
    );
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<BetChanged>(paths.bets, betBody(draft)).then(
      (changed) => {
        setSending({ status: "done", changed });
        // The next bet starts empty but for where it was placed, its sport and how its game
        // is named.
        setDraft({ ...EMPTY, book: draft.book, sport: draft.sport, lookup: draft.lookup });
        onAdded();
      },
      (error: unknown) => {
        setSending({ status: "error", message: failure(error) });
      },
    );
  }

  const busy = sending.status === "sending";
  return (
    <details className="bet-form">
      <summary>Add a bet</summary>
      <form onSubmit={submit}>
        <Field id="bet-book" label="Book">
          <select
            id="bet-book"
            value={draft.book}
            onChange={(event) => {
              set("book", event.target.value === "draftkings" ? "draftkings" : "fanduel");
            }}
          >
            <option value="fanduel">FanDuel</option>
            <option value="draftkings">DraftKings</option>
          </select>
        </Field>
        <Field id="bet-sport" label="Sport">
          <select
            id="bet-sport"
            value={draft.sport}
            onChange={(event) => {
              set("sport", event.target.value);
            }}
          >
            {SPORTS.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        <fieldset className="choice">
          <legend>The game</legend>
          <label>
            <input
              type="radio"
              name="bet-game"
              checked={draft.lookup}
              onChange={() => {
                setDraft((now) => ({ ...now, lookup: true, kickoffDay: "", kickoffTime: "" }));
              }}
            />{" "}
            Look it up by team
          </label>
          <label>
            <input
              type="radio"
              name="bet-game"
              checked={!draft.lookup}
              onChange={() => {
                setDraft((now) => ({ ...now, lookup: false, kickoffDay: "", kickoffTime: "" }));
              }}
            />{" "}
            In my own words
          </label>
        </fieldset>
        {draft.lookup ? (
          <>
            <Field id="bet-team" label="Team" hint="Part of a team's name, such as chiefs.">
              {text("game", "bet-team", { hinted: true })}
            </Field>
            <Field id="bet-day" label="Day of the game" hint="For a bet placed a while ago.">
              {text("kickoffDay", "bet-day", { type: "date", hinted: true })}
            </Field>
          </>
        ) : (
          <>
            <Field id="bet-event" label="Game" hint="Such as Cowboys at Chiefs.">
              {text("event", "bet-event", { hinted: true })}
            </Field>
            <Field id="bet-day" label="Day of the game">
              {text("kickoffDay", "bet-day", { type: "date" })}
            </Field>
            <Field id="bet-kickoff" label="Kickoff time">
              {text("kickoffTime", "bet-kickoff", { type: "time" })}
            </Field>
          </>
        )}
        <Field id="bet-market" label="Market">
          <select
            id="bet-market"
            value={draft.market}
            onChange={(event) => {
              set("market", event.target.value);
            }}
          >
            {MARKETS.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        {draft.market === "other" && (
          <>
            <Field
              id="bet-other"
              label="Market name"
              hint="The odds provider's, for a prop, such as player_pass_yds."
            >
              {text("other", "bet-other", { hinted: true })}
            </Field>
            <Field id="bet-player" label="Player" hint="The full name, for a prop.">
              {text("player", "bet-player", { hinted: true })}
            </Field>
          </>
        )}
        <Field id="bet-pick" label="Pick" hint="A team, over or under.">
          {text("pick", "bet-pick", { hinted: true })}
        </Field>
        {WITH_A_LINE.has(draft.market) && (
          <Field id="bet-point" label="Line" hint="Such as -6.5 or 44.5.">
            {text("point", "bet-point", { hinted: true })}
          </Field>
        )}
        {draft.market === "parlay" && (
          <Field id="bet-legs" label="Legs">
            {text("legs", "bet-legs")}
          </Field>
        )}
        <Field
          id="bet-odds"
          label="Odds"
          hint="As the book listed them, before any boost, such as -110 or +150."
        >
          {text("odds", "bet-odds", { hinted: true })}
        </Field>
        <Field id="bet-stake" label="Stake" hint="In dollars.">
          {text("stake", "bet-stake", { hinted: true })}
        </Field>
        <label className="check">
          <input
            type="checkbox"
            checked={draft.bonusBet}
            onChange={(event) => {
              set("bonusBet", event.target.checked);
            }}
          />{" "}
          The stake was a bonus bet
        </label>
        <Field id="bet-boost" label="Profit boost, in percent">
          {text("boost", "bet-boost")}
        </Field>
        <Field id="bet-boost-cap" label="Boost cap, in dollars">
          {text("boostCap", "bet-boost-cap")}
        </Field>
        <Field id="bet-placed" label="Day placed" hint="Now, if left empty.">
          {text("placedDay", "bet-placed", { type: "date", hinted: true })}
        </Field>
        <Field id="bet-placed-time" label="Time placed" hint="The start of the day, if left empty.">
          {text("placedTime", "bet-placed-time", { type: "time", hinted: true })}
        </Field>
        <Field id="bet-note" label="Note">
          {text("note", "bet-note")}
        </Field>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Logging…" : "Log this bet"}
        </button>
        {sending.status === "error" && (
          <p className="error" role="alert">
            <Prose text={sending.message} />
          </p>
        )}
        {sending.status === "done" && (
          <div role="status">
            <Outline items={sending.changed.lines} />
          </div>
        )}
      </form>
    </details>
  );
}

const RESULTS: [string, string][] = [
  ["won", "Won"],
  ["lost", "Lost"],
  ["push", "Push"],
  ["void", "Void"],
  ["cash_out", "Cash out"],
];

/**
 * The form under an open bet that records how it ended, as `sportstools bets settle` does.
 * A cash-out needs what the book paid back. `onSettled` gets what the service said.
 */
export function SettleBet({
  betId,
  onSettled,
}: {
  betId: number;
  onSettled: (changed: BetChanged) => void;
}) {
  const [result, setResult] = useState("won");
  const [payout, setPayout] = useState("");
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `settle-${String(betId)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    const body = { result, payout: result === "cash_out" ? figure(payout) : undefined };
    post<BetChanged>(paths.settle(betId), body).then(onSettled, (error: unknown) => {
      setSending({ status: "error", message: failure(error) });
    });
  }

  const busy = sending.status === "sending";
  return (
    <form className="settle" onSubmit={submit}>
      <label htmlFor={id}>Result</label>{" "}
      <select
        id={id}
        value={result}
        onChange={(event) => {
          setResult(event.target.value);
        }}
      >
        {RESULTS.map(([value, name]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </select>{" "}
      {result === "cash_out" && (
        <>
          <label htmlFor={`${id}-payout`}>Paid back</label>{" "}
          <input
            id={`${id}-payout`}
            type="text"
            autoComplete="off"
            value={payout}
            onChange={(event) => {
              setPayout(event.target.value);
            }}
          />{" "}
        </>
      )}
      <button type="submit" disabled={busy} aria-busy={busy}>
        {busy ? "Settling…" : `Settle bet ${String(betId)}`}
      </button>
      {sending.status === "error" && (
        <p className="error" role="alert">
          <Prose text={sending.message} />
        </p>
      )}
    </form>
  );
}
