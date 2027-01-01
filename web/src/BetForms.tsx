import { useState } from "react";
import type { SubmitEvent } from "react";

import { ApiError, paths, post } from "./api";
import { Outline, Prose } from "./components";
import { failure, Field, figure, moment, SPORTS, wasLost, words } from "./forms";
import type { BetChanged, Settled } from "./types";
import { LOST_MS } from "./useReport";

// The forms that add a bet to the log and settle one, or change a settled bet's result, as
// `bets add` and `bets settle` do. The service checks every value and says, in the command
// line's words, what was logged or why it was not: these forms only gather what was typed.
// Where the command line would name one of its options, a refusal or the line on a bet's
// closing price names one of this form's boxes by its label, from BET_FORM in
// src/sportstools/api/reports.py. A label renamed here is renamed there too:
// tests/api/test_bet_log.py fails until it is.

type Sending =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; changed: BetChanged }
  /** `lost` is when it was sent and its answer lost, if it was: the bet may be in the log. */
  | { status: "error"; message: string; lost: { sentAt: number; lostAt: number } | null };

const MARKETS: [string, string][] = [
  ["h2h", "Moneyline"],
  ["spreads", "Spread"],
  ["totals", "Total"],
  ["alternate_spreads", "Alternate spread"],
  ["alternate_totals", "Alternate total"],
  ["parlay", "Parlay"],
  ["other", "Player prop or other"],
];

/** The markets a bet has a line in. */
const WITH_A_LINE = new Set(["spreads", "totals", "alternate_spreads", "alternate_totals", "other"]);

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

// Whether the bets on the page can show a bet whose answer was lost.
export const READ_BEFORE =
  "The bets below were read before you sent this. They are read again once the service answers.";
export const READ_SINCE =
  "The bets below have been read again since you sent this. The service may still be at work on it, so they go on being read for a minute.";
export const READ_LATER = "The bets below were read again a minute or more after you sent this.";

/**
 * Which of these holds for a bet sent at `sentAt` whose answer was lost at `lostAt`, with the bets
 * asked for at `readAt`. They can be read while the bet is on its way, as when another is settled.
 */
function standing(sentAt: number, lostAt: number, readAt: number | null): string {
  if (readAt === null || readAt <= sentAt) return READ_BEFORE;
  return readAt < lostAt + LOST_MS ? READ_SINCE : READ_LATER;
}

/**
 * The bet as the service takes it, with each field but the form's id named as `bets add`'s
 * option is.
 */
function betBody(draft: Draft, formId: string): Record<string, unknown> {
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
    form_id: formId,
  };
}

/**
 * The form that logs a bet you have placed, as `sportstools bets add` does. A game looked
 * up by a team's name is matched to the odds provider's game, which costs no credits, so the
 * bet can get a closing price. `onAdded` reloads the log once it is in.
 *
 * The form goes with an id of its own, so the service logs it once however often it comes: a
 * browser can send it again by itself, and you can once its answer was lost. The id is new when
 * anything in the form changes, and when its bet is logged, so that two bets alike are both logged.
 *
 * So a form changed after its answer was lost can log its bet again. The form then says whether the
 * bets on the page were read since it was sent, and how long after. `readAt` is when they were
 * asked for. The service can save the bet after its answer is lost, so a look at them only
 * shows whether it is in once they were read a while later.
 */
export function AddBet({ onAdded, readAt }: { onAdded: () => void; readAt: number | null }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  // A browser makes one only over https or on the service's own computer, and the service is
  // reached in no other way.
  const [formId, setFormId] = useState(() => crypto.randomUUID());
  const [sending, setSending] = useState<Sending>({ status: "idle" });

  /** Fill in some of the form, which is another form from then on. */
  function change(changes: Partial<Draft>) {
    setDraft((now) => ({ ...now, ...changes }));
    setFormId(crypto.randomUUID());
  }

  function set<K extends keyof Draft>(name: K, value: Draft[K]) {
    change({ [name]: value });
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
    const sentAt = performance.now();
    setSending({ status: "sending" });
    post<BetChanged>(paths.bets, betBody(draft, formId)).then(
      (changed) => {
        setSending({ status: "done", changed });
        // The next bet starts empty but for where it was placed, its sport and how its game
        // is named.
        change({ ...EMPTY, book: draft.book, sport: draft.sport, lookup: draft.lookup });
        onAdded();
      },
      (error: unknown) => {
        const lostAt = error instanceof ApiError ? error.lostAt : null;
        const lost = lostAt === null ? null : { sentAt, lostAt };
        setSending({ status: "error", message: failure(error), lost });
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
                change({ lookup: true, kickoffDay: "", kickoffTime: "" });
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
                change({ lookup: false, kickoffDay: "", kickoffTime: "" });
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
        {sending.status === "error" && sending.lost !== null && (
          <p role="status">{standing(sending.lost.sentAt, sending.lost.lostAt, readAt)}</p>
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

/** Where the form under a bet stands. A refusal stays in view until it is sent again. */
type Settling = { status: "idle" } | { status: "sending" } | { status: "error"; message: string };

/** A bet as the page showed it: its version, and how it ended, or null while it is open. */
interface Shown {
  version: string;
  settled: Settled | null;
}

/**
 * The form under a bet that records how it ended, as `sportstools bets settle` does. Under an
 * open bet it settles it. Under a settled bet, Change result opens it to change the result,
 * starting from how the bet ended, with a box for the reason: the service keeps the bet's
 * earlier row with it in the log's history. A cash-out needs what the book paid back.
 *
 * It sends the version of the bet the page showed, so the service refuses a bet that changed
 * since, such as by settling elsewhere or by a closing price kept. `onSettled` gets what the
 * service said, and `onRefused` gets what it said when it would not record the result, so the
 * page can be read again and say so should the bet have gone from the log, and whether its
 * answer was lost, so that the result may be recorded all the same. What it said stays
 * in view here, even when the bet now shows as settled. A change of result refused keeps what
 * was picked and typed. An open bet settled elsewhere meanwhile now shows Change result, which
 * starts from the result it has, as the service's words say: pick its result again.
 */
export function SettleBet({
  betId,
  version,
  settled,
  onSettled,
  onRefused,
}: {
  betId: number;
  version: string;
  settled: Settled | null;
  onSettled: (changed: BetChanged) => void;
  onRefused: (message: string, lost: boolean) => void;
}) {
  const [result, setResult] = useState("won");
  const [payout, setPayout] = useState("");
  const [reason, setReason] = useState("");
  // Whether the form that changes a settled bet's result is open.
  const [changing, setChanging] = useState(false);
  // The bet as the page showed it when a result was recorded for it here. Nothing more is
  // offered under the bet until the page has read it again, even when reading the log again
  // fails. A read gives a settled bet's `settled` afresh, so a bet settled again just as it
  // was, whose version stays the same, is offered again once the page has read it.
  const [doneFor, setDoneFor] = useState<Shown | null>(null);
  const [sending, setSending] = useState<Settling>({ status: "idle" });
  const id = `settle-${String(betId)}`;

  if (doneFor !== null && doneFor.version === version && doneFor.settled === settled) return null;

  /**
   * What the book paid back, as sent: a cash-out's, from its box. A settled bet left with the
   * result it has keeps what it was paid, so changing nothing changes nothing.
   */
  function paid(): number | string | undefined {
    if (result === "cash_out") return figure(payout);
    if (settled !== null && result === settled.result) return settled.payout ?? undefined;
    return undefined;
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    const body = { version, result, payout: paid(), reason: settled === null ? undefined : reason };
    post<BetChanged>(paths.settle(betId), body).then(
      (changed) => {
        setDoneFor({ version, settled });
        setChanging(false);
        setSending({ status: "idle" });
        onSettled(changed);
      },
      (error: unknown) => {
        const message = failure(error);
        setSending({ status: "error", message });
        onRefused(message, wasLost(error));
      },
    );
  }

  const refused = sending.status === "error" && (
    <p className="error" role="alert">
      <Prose text={sending.message} />
    </p>
  );
  if (settled !== null && !changing) {
    return (
      <div className="settle">
        <button
          type="button"
          onClick={() => {
            setResult(settled.result);
            setPayout(settled.payout === null ? "" : String(settled.payout));
            setReason("");
            setSending({ status: "idle" });
            setChanging(true);
          }}
        >
          Change result of bet {betId}
        </button>
        {refused}
      </div>
    );
  }
  const busy = sending.status === "sending";
  return (
    <form className="settle" onSubmit={submit}>
      {settled !== null && <p>Change the result of bet {betId}?</p>}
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
      {settled === null ? (
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Settling…" : `Settle bet ${String(betId)}`}
        </button>
      ) : (
        <>
          <p>
            <label htmlFor={`${id}-reason`}>Reason</label>{" "}
            <input
              id={`${id}-reason`}
              className="reason"
              type="text"
              aria-describedby={`${id}-hint`}
              autoComplete="off"
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
              }}
            />{" "}
            <span className="soft" id={`${id}-hint`}>
              Such as picked the wrong result.
            </span>
          </p>
          <p>
            <button type="submit" disabled={busy} aria-busy={busy}>
              {busy ? "Changing…" : "Change it"}
            </button>{" "}
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setChanging(false);
                setSending({ status: "idle" });
              }}
            >
              Keep it
            </button>
          </p>
        </>
      )}
      {refused}
    </form>
  );
}
