import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Prose } from "./components";
import { failure } from "./forms";
import type { BetChanged } from "./types";

// The button under every bet on the Bets page, open or settled, that removes a bet logged by
// mistake, as `sportstools bets remove` does. It asks first, with a box for the reason, and
// only gathers what was typed: the service checks it, keeps the bet's whole row with the
// reason in the log's history, and says what it removed and where it is kept. It sends the
// version of the bet the page showed, so the service refuses a bet that changed since, such
// as by settling or by a closing price kept, and the page is then read again to show it as it
// is now.

// Once a bet is removed nothing more can be done with it here, even when reading the log
// again fails and its card stays until the page is next read.
type Sending =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "removed" }
  | { status: "error"; message: string };

/**
 * The button under a bet that removes it from the log, after asking why. `version` is the
 * bet's version as the page shows it. `onRemoved` gets what the service said, and `onRefused`
 * is told when the service would not remove it, so the page can be read again.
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
  onRefused: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const id = `remove-${String(betId)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    post<BetChanged>(paths.remove(betId), { version, reason }).then(
      (changed) => {
        setSending({ status: "removed" });
        onRemoved(changed);
      },
      (error: unknown) => {
        setSending({ status: "error", message: failure(error) });
        onRefused();
      },
    );
  }

  if (sending.status === "removed") return null;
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
