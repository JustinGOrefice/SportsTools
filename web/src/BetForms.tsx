import { useState } from "react";
import type { ReactNode, SubmitEvent } from "react";

import { paths, post } from "./api";
import { Outline, Prose } from "./components";
import type { BetChanged } from "./types";

// The forms that add a bet to the log and settle one, as `bets add` and `bets settle` do.
// The service checks every value and says, in the command line's words, what was logged
// or why it was not: these forms only gather what was typed.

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
  /** Whether the game is looked up by a team's name, or given in your own words. */
  lookup: boolean;
  game: string;
  event: string;
  kickoff: string;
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
  placed: string;
  note: string;
}

const EMPTY: Draft = {
  book: "fanduel",
  lookup: true,
  game: "",
  event: "",
  kickoff: "",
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
  placed: "",
  note: "",
};

/** The bet as the service takes it, with each field named as `bets add`'s option is. */
function betBody(draft: Draft): Record<string, unknown> {
  const other = draft.market === "other";
  return {
    book: draft.book,
    game: draft.lookup ? words(draft.game) : undefined,
    event: draft.lookup ? undefined : words(draft.event),
    kickoff: words(draft.kickoff),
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
    placed: words(draft.placed),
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
        // The next bet starts empty but for where it was placed and how its game is named.
        setDraft({ ...EMPTY, book: draft.book, lookup: draft.lookup });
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
        <fieldset className="choice">
          <legend>The game</legend>
          <label>
            <input
              type="radio"
              name="bet-game"
              checked={draft.lookup}
              onChange={() => {
                setDraft((now) => ({ ...now, lookup: true, kickoff: "" }));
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
                setDraft((now) => ({ ...now, lookup: false, kickoff: "" }));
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
              {text("kickoff", "bet-day", { type: "date", hinted: true })}
            </Field>
          </>
        ) : (
          <>
            <Field id="bet-event" label="Game" hint="Such as Cowboys at Chiefs.">
              {text("event", "bet-event", { hinted: true })}
            </Field>
            <Field id="bet-kickoff" label="Kickoff">
              {text("kickoff", "bet-kickoff", { type: "datetime-local" })}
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
        <Field id="bet-placed" label="Placed" hint="Now, if left empty.">
          {text("placed", "bet-placed", { type: "datetime-local", hinted: true })}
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
