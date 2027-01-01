import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Lines, Outline, Prose } from "./components";
import { failure, Field, figure } from "./forms";
import type { BetChanged, Play } from "./types";

// The form under a promotion's best play, under its hedge, under a same-game parlay whose price
// was checked, and under a smart bet, that adds the bet to the bet log once the owner has placed
// it by hand. It starts from the report's price and stake, for the owner to change to what the
// sportsbook's app gave, and only sends what the boxes hold: the service works the bet out
// again, logs it with what its promotion adds, and says in the engine's words what was logged or
// why it was not. It places no bet.

type Sending =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; logged: BetChanged }
  | { status: "error"; message: string };

/** The button that opens each form. A hedge on another bet comes with that bet first. */
const OPENS: Record<Play["kind"], string> = {
  play: "Log this bet",
  first: "Log the first bet",
  hedge: "Log the hedge",
};

/** What a box holds, as the service takes it. An empty one is null: the bet needs it. */
export type Typed = number | string | null;

/** The button that logs one recommended bet, or that it is in the log already. */
export function LogPlay({ play }: { play: Play }) {
  if (play.logged !== null) return <Lines lines={[play.logged]} soft />;
  return (
    <LogForm
      id={`log-play-${String(play.section)}-${play.kind}`}
      opens={OPENS[play.kind]}
      bet={play.bet}
      report={play}
      send={(odds, stake) =>
        post<BetChanged>(paths.promoLog, {
          promotion: play.promotion,
          version: play.version,
          odds,
          stake,
        })
      }
    />
  );
}

/**
 * The button that opens the form to log one bet. Once the bet is logged the form goes and what
 * was logged stays, so one press cannot become two bets.
 */
export function LogForm({
  id,
  opens,
  bet,
  report,
  hold = false,
  send,
}: {
  id: string;
  /** What the button says. */
  opens: string;
  /** The bet in words. */
  bet: string;
  /** The report's odds and stake, which the boxes start from, and what the form says. */
  report: { odds: string; stake: string; says: string[] };
  /**
   * Whether an open form keeps what it opened with when the page is read again. By then the bet
   * may be placed at those figures, and a new one would be logged in their place unseen.
   */
  hold?: boolean;
  send: (odds: Typed, stake: Typed) => Promise<BetChanged>;
}) {
  const [asking, setAsking] = useState(false);
  const [opened, setOpened] = useState(report);
  const shown = hold ? opened : report;
  // What was typed, or null for a box not touched, which shows the report's figure.
  const [odds, setOdds] = useState<string | null>(null);
  const [stake, setStake] = useState<string | null>(null);
  const [sending, setSending] = useState<Sending>({ status: "idle" });

  function close() {
    setAsking(false);
    setOdds(null);
    setStake(null);
    setSending({ status: "idle" });
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    send(figure(odds ?? shown.odds) ?? null, figure(stake ?? shown.stake) ?? null).then(
      (logged) => {
        setSending({ status: "done", logged });
      },
      (error: unknown) => {
        setSending({ status: "error", message: failure(error) });
      },
    );
  }

  if (sending.status === "done") {
    return (
      <div role="status">
        <Outline items={sending.logged.lines} />
      </div>
    );
  }
  if (!asking) {
    return (
      <button
        type="button"
        className="log-play"
        // A page has a button like this for each promotion, so each says which bet is its own.
        aria-label={`${opens}: ${bet}`}
        onClick={() => {
          setOpened(report);
          setAsking(true);
        }}
      >
        {opens}
      </button>
    );
  }
  const busy = sending.status === "sending";
  return (
    <form className="bet-form log-play" aria-label={`Log ${bet}`} onSubmit={submit}>
      <p>
        <strong>{bet}</strong>
      </p>
      <Lines lines={shown.says} />
      <Field id={`${id}-odds`} label="Odds" hint="American odds, such as -110 or +150.">
        <input
          id={`${id}-odds`}
          type="text"
          aria-describedby={`${id}-odds-hint`}
          autoComplete="off"
          value={odds ?? shown.odds}
          onChange={(event) => {
            setOdds(event.target.value);
          }}
        />
      </Field>
      <Field id={`${id}-stake`} label="Stake" hint="In dollars.">
        <input
          id={`${id}-stake`}
          type="text"
          inputMode="decimal"
          aria-describedby={`${id}-stake-hint`}
          autoComplete="off"
          value={stake ?? shown.stake}
          onChange={(event) => {
            setStake(event.target.value);
          }}
        />
      </Field>
      <p>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Logging…" : "Log it"}
        </button>{" "}
        <button type="button" disabled={busy} onClick={close}>
          Not now
        </button>
      </p>
      {sending.status === "error" && (
        <p className="error" role="alert">
          <Prose text={sending.message} />
        </p>
      )}
    </form>
  );
}
