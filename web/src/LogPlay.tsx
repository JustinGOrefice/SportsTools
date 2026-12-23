import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Lines, Outline, Prose } from "./components";
import { failure, Field, figure } from "./forms";
import type { BetChanged, Play } from "./types";

// The form under a promotion's best play, and under its hedge, that adds the bet to the bet
// log once the owner has placed it by hand. It starts from the price and the stake of the
// report, for the owner to change to what the sportsbook's app gave, and only sends what the
// boxes hold: the service works the play out again, logs it with what its promotion adds, and
// says in the engine's words what was logged or why it was not. It places no bet.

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

/**
 * The button that opens the form to log one recommended bet. Once the bet is logged the form
 * goes and what was logged stays, so one press cannot become two bets. A bet in the log
 * already, as when the page is opened again, says so in place of the button.
 */
export function LogPlay({ play }: { play: Play }) {
  const [asking, setAsking] = useState(false);
  // What was typed, or null for a box not touched, which shows the report's figure as it now is.
  const [odds, setOdds] = useState<string | null>(null);
  const [stake, setStake] = useState<string | null>(null);
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `log-play-${String(play.section)}-${play.kind}`;

  function close() {
    setAsking(false);
    setOdds(null);
    setStake(null);
    setSending({ status: "idle" });
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<BetChanged>(paths.promoLog, {
      promotion: play.promotion,
      version: play.version,
      // An empty box goes as null, which the service says the bet needs.
      odds: figure(odds ?? play.odds) ?? null,
      stake: figure(stake ?? play.stake) ?? null,
    }).then(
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
  if (play.logged !== null) return <Lines lines={[play.logged]} soft />;
  if (!asking) {
    return (
      <button
        type="button"
        className="log-play"
        // A page has a button like this for each promotion, so each says which bet is its own.
        aria-label={`${OPENS[play.kind]}: ${play.bet}`}
        onClick={() => {
          setAsking(true);
        }}
      >
        {OPENS[play.kind]}
      </button>
    );
  }
  const busy = sending.status === "sending";
  return (
    <form className="bet-form log-play" aria-label={`Log ${play.bet}`} onSubmit={submit}>
      <p>
        <strong>{play.bet}</strong>
      </p>
      <Lines lines={play.says} />
      <Field id={`${id}-odds`} label="Odds" hint="As the app gave them, such as -110 or +150.">
        <input
          id={`${id}-odds`}
          type="text"
          aria-describedby={`${id}-odds-hint`}
          autoComplete="off"
          value={odds ?? play.odds}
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
          value={stake ?? play.stake}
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
