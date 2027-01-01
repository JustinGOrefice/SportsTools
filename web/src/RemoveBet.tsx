import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Prose } from "./components";
import { failure, wasLost } from "./forms";
import type { BetChanged } from "./types";

// The button under every bet on the Bets page, open or settled, that removes a bet logged by
// mistake, as `sportstools bets remove` does. It asks first, with a box for the reason, and
// only gathers what was typed: the service checks it, keeps the bet's whole row with the
// reason in the log's history, and says what it removed and where it is kept. It sends the
// version of the bet the page showed, so the service refuses a bet that changed since, such
// as by settling or by a closing price kept, and the page is then read again to show it as it
// is now.

type Sending = { status: "idle" } | { status: "sending" } | { status: "error"; message: string };

/**
 * The button under a bet that removes it from the log, after asking why. `version` is the
 * bet's version as the page shows it. `onRemoved` gets what the service said, and the page
 * takes the button away. `onRefused` gets what the service said when it would not remove
 * it, so the page can be read again and say so should the bet have gone from the log, and
 * whether its answer was lost, so that the bet may be removed all the same.
 */
export function RemoveBet({
  betId,
  version,
  onRemoved,
  onRefused,
}: {
  betId: number;
  version: string;
  onRemoved: (changed: BetChanged) => void;
  onRefused: (message: string, lost: boolean) => void;
}) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `remove-${String(betId)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<BetChanged>(paths.remove(betId), { version, reason }).then(onRemoved, (error: unknown) => {
      const message = failure(error);
      setSending({ status: "error", message });
      onRefused(message, wasLost(error));
    });
  }

  if (!asking) {
    return (
      <div className="remove">
        <button
          type="button"
          onClick={() => {
            setAsking(true);
          }}
        >
          Remove bet {betId}
        </button>
      </div>
    );
  }
  const busy = sending.status === "sending";
  return (
    <form className="remove" onSubmit={submit}>
      <p>Remove bet {betId} from the log?</p>
      <label htmlFor={id}>Reason</label>{" "}
      <input
        id={id}
        type="text"
        aria-describedby={`${id}-hint`}
        autoComplete="off"
        value={reason}
        onChange={(event) => {
          setReason(event.target.value);
        }}
      />{" "}
      <span className="soft" id={`${id}-hint`}>
        Such as logged twice.
      </span>
      <p>
        <button type="submit" disabled={busy} aria-busy={busy}>
          {busy ? "Removing…" : "Remove it"}
        </button>{" "}
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setAsking(false);
            setSending({ status: "idle" });
          }}
        >
          Keep it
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
