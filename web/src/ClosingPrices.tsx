import { useState } from "react";

import { paths, post } from "./api";
import { Lines, Outline, Prose } from "./components";
import { plural } from "./format";
import { failure, wasLost } from "./forms";
import type { BetChanged, Closing } from "./types";

// The closing prices of the open bets about to kick off, on the Bets page. They are read only
// when a button here is pressed, since a read costs credits of The Odds API: Read closing
// prices reads the moneylines, spreads and totals due, as `bets close` does, and Read all
// closing prices reads the player props and alternate lines as well, one game at a time, as
// `bets close --props` does. The service says what is due, what each read costs and what a
// read found. Its lines name these buttons by their labels, from BETS_PAGE in
// src/sportstools/api/reports.py: a button renamed here is renamed there too, and
// tests/api/test_bet_closing.py fails until it is.

const READ = "Read closing prices";
const READ_PROPS = "Read all closing prices";

type Reading =
  | { status: "idle" }
  | { status: "reading"; props: boolean }
  | { status: "error"; message: string }
  | { status: "done"; said: BetChanged };

/** What a button says its read costs: nothing when the prices kept are reused for free. */
function cost(credits: number, upTo: boolean): string {
  if (credits === 0) return "";
  return ` (${upTo ? "up to " : ""}${plural(credits, "credit", "credits")})`;
}

/**
 * Where the closing prices due stand, and the buttons that read them. `onRead` is called
 * once a read is kept in the log, so the page can show the log as it now is, and `onLost` when
 * its answer was lost, so that one may have been kept.
 */
export function ClosingPrices({
  closing,
  onRead,
  onLost,
}: {
  closing: Closing;
  onRead: () => void;
  onLost: () => void;
}) {
  const [reading, setReading] = useState<Reading>({ status: "idle" });

  function read(props: boolean) {
    setReading({ status: "reading", props });
    post<BetChanged>(paths.close, { props }).then(
      (said) => {
        setReading({ status: "done", said });
        onRead();
      },
      (error: unknown) => {
        setReading({ status: "error", message: failure(error) });
        if (wasLost(error)) onLost();
      },
    );
  }

  const busy = reading.status === "reading";
  const withProps = reading.status === "reading" && reading.props;
  const disabled = busy || !closing.can_read;
  // The props and alternate lines are read as well as the rest, so their button counts both.
  const propCost = cost(closing.credits + closing.prop_credits, closing.prop_credits > 0);
  return (
    <section className="closing" aria-labelledby="closing-prices">
      <h2 id="closing-prices">Closing prices</h2>
      <Lines lines={closing.lines} soft />
      <div className="buttons">
        {closing.main && (
          <button
            type="button"
            onClick={() => {
              read(false);
            }}
            disabled={disabled}
            aria-busy={busy && !withProps}
          >
            {busy && !withProps ? "Reading prices…" : `${READ}${cost(closing.credits, false)}`}
          </button>
        )}
        {closing.props && (
          <button
            type="button"
            onClick={() => {
              read(true);
            }}
            disabled={disabled}
            aria-busy={withProps}
          >
            {withProps ? "Reading prices…" : `${READ_PROPS}${propCost}`}
          </button>
        )}
      </div>
      {reading.status === "error" && (
        <p className="error" role="alert">
          <Prose text={reading.message} />
        </p>
      )}
      {reading.status === "done" && (
        <div role="status">
          <Outline items={reading.said.lines} />
        </div>
      )}
    </section>
  );
}
