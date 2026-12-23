import { useState } from "react";
import type { SubmitEvent } from "react";

import { get, paths, post } from "./api";
import { Lines, Loaded, Notes, Outline, PricesBar, Prose } from "./components";
import { LogPlay } from "./LogPlay";
import { AddPromotion, RemovePromotion } from "./PromoForm";
import type {
  PromoChanged,
  PromosPage as Promos,
  SameGameCheck,
  SameGameLogged,
  SameGamePair,
} from "./types";
import { useReport } from "./useReport";

/**
 * The best use of each promotion in the promotions file. Opening the page shows what the
 * prices last read allow. Prices are only read when the button is pressed.
 *
 * A promotion can be added to the file with the form at the top, and one that has been used
 * taken out of it with the button under it. Neither reads prices.
 *
 * Under each promotion's best play, and under its hedge, a button opens a form that adds the
 * bet to the bet log once it is placed. It records the bet and places nothing.
 *
 * Under a parlay boost, each same-game parlay listed has a form to check the price the
 * book's app offers for it. A check reads no prices, so it costs nothing. A price worth
 * taking can be logged, once placed, with a press.
 */
export function PromosPage() {
  const { report, acting, actionError, act, again } = useReport<Promos>(paths.promos);
  // What taking a promotion out said, shown once its card has gone.
  const [removed, setRemoved] = useState<PromoChanged | null>(null);
  return (
    <main>
      <Loaded report={report} loading="Loading.">
        {(page) => (
          <>
            <h1>{page.heading}</h1>
            <PricesBar
              prices={page.prices}
              reading={acting}
              error={actionError}
              read={() => {
                act(paths.promoPrices);
              }}
            />
            <AddPromotion
              onAdded={() => {
                setRemoved(null);
                again();
              }}
            />
            {removed !== null && (
              <div role="status">
                <Outline items={removed.lines} />
              </div>
            )}
            <Outline
              items={page.promotions}
              // Each card is keyed by its promotion, so a question asked under one stays with
              // it when another is added or taken out.
              keyOf={(index) => page.entered[index] ?? `at ${String(index)}`}
              under={(index, line) => (
                <>
                  {page.plays
                    .filter((play) => play.section === index && play.line === line)
                    .map((play) => (
                      <LogPlay key={play.version} play={play} />
                    ))}
                  {page.not_logged
                    .filter((play) => play.section === index && play.line === line)
                    .map((play) => (
                      <Lines key={play.text} lines={[play.text]} soft />
                    ))}
                </>
              )}
              after={(index) => {
                const name = page.entered[index];
                return (
                  <>
                    {page.same_game
                      .filter((pair) => pair.section === index)
                      .map((pair) => (
                        // A new read can list other pairs under the same numbers, so a check
                        // made against the last list is cleared with it.
                        <PriceCheck key={`${page.heading} ${String(pair.number)} ${pair.pair}`} pair={pair} />
                      ))}
                    {name !== undefined && (
                      <RemovePromotion
                        name={name}
                        onRemoved={(said) => {
                          setRemoved(said);
                          again();
                        }}
                      />
                    )}
                  </>
                );
              }}
            />
            <Lines lines={page.remarks} />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}

type Checked =
  | { status: "idle" }
  | { status: "checking" }
  | { status: "done"; check: SameGameCheck; price: string }
  | { status: "error"; message: string };

/** A form to type the price the app offers for one same-game parlay, and what it is worth. */
function PriceCheck({ pair }: { pair: SameGamePair }) {
  const [price, setPrice] = useState("");
  const [checked, setChecked] = useState<Checked>({ status: "idle" });
  const id = `same-game-${String(pair.section)}-${String(pair.number)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const typed = price.trim();
    if (typed === "") return;
    setChecked({ status: "checking" });
    get<SameGameCheck>(paths.promoSameGame, {
      promotion: pair.promotion,
      number: pair.number,
      price: typed,
      pair: pair.pair,
    }).then(
      (check) => {
        setChecked({ status: "done", check, price: typed });
      },
      (error: unknown) => {
        const message = error instanceof Error ? error.message : "Something went wrong.";
        setChecked({ status: "error", message });
      },
    );
  }

  const checking = checked.status === "checking";
  return (
    <form className="price-check" onSubmit={submit}>
      <label htmlFor={id}>
        Price the app offers for {pair.number}. {pair.pair}
      </label>{" "}
      <input
        id={id}
        type="text"
        inputMode="text"
        placeholder="+250"
        autoComplete="off"
        value={price}
        onChange={(event) => {
          setPrice(event.target.value);
        }}
      />{" "}
      <button type="submit" disabled={checking || price.trim() === ""} aria-busy={checking}>
        {checking ? "Checking…" : "Check price"}
      </button>
      {checked.status === "error" && (
        <p className="error" role="alert">
          <Prose text={checked.message} />
        </p>
      )}
      {checked.status === "done" && (
        <div role="status">
          <Outline items={checked.check.lines} />
          {checked.check.log !== null && (
            <>
              <p>
                <Prose text={checked.check.log.text} />
              </p>
              <pre>
                <code>{checked.check.log.command}</code>
              </pre>
              <LogBet pair={pair} price={checked.price} />
            </>
          )}
        </div>
      )}
    </form>
  );
}

type Logging =
  | { status: "idle" }
  | { status: "logging" }
  | { status: "done"; logged: SameGameLogged }
  | { status: "error"; message: string };

/**
 * A button that adds the parlay, placed at the price just checked, to the bet log. The
 * service checks the price again and logs only one worth taking. Once logged, the button
 * goes, so one press cannot become two bets.
 */
function LogBet({ pair, price }: { pair: SameGamePair; price: string }) {
  const [logging, setLogging] = useState<Logging>({ status: "idle" });

  function press() {
    setLogging({ status: "logging" });
    post<SameGameLogged>(paths.promoSameGameLog, {
      promotion: pair.promotion,
      number: pair.number,
      price,
      pair: pair.pair,
    }).then(
      (logged) => {
        setLogging({ status: "done", logged });
      },
      (error: unknown) => {
        const message = error instanceof Error ? error.message : "Something went wrong.";
        setLogging({ status: "error", message });
      },
    );
  }

  if (logging.status === "done") {
    return (
      <div role="status">
        <Outline items={logging.logged.lines} />
      </div>
    );
  }
  const busy = logging.status === "logging";
  return (
    <>
      <button type="button" onClick={press} disabled={busy} aria-busy={busy}>
        {busy ? "Logging…" : "Log this bet"}
      </button>
      {logging.status === "error" && (
        <p className="error" role="alert">
          <Prose text={logging.message} />
        </p>
      )}
    </>
  );
}
