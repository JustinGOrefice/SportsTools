import { useState } from "react";
import type { SubmitEvent } from "react";

import { get, paths, post } from "./api";
import { Lines, Loaded, Notes, Outline, PricesBar, Prose } from "./components";
import { LogForm, LogPlay, LostLines, useLostBets } from "./LogPlay";
import type { OnLost } from "./LogPlay";
import { AddPromotion, RemovePromotion } from "./PromoForm";
import type {
  BetChanged,
  PromoChanged,
  PromosPage as Promos,
  SameGameCheck,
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
 * bet to the bet log once it is placed. It records the bet and places nothing. When the log could
 * not be read, the page says above them that none was looked for in it.
 *
 * Under a parlay boost, each same-game parlay listed has a form to check the price the
 * book's app offers for it. A check reads no prices, so it costs nothing. A price worth
 * taking has the same form to log it, once placed, unless it is in the log already.
 */
export function PromosPage() {
  const { report, acting, actionError, act, readAt, again } = useReport<Promos>(
    paths.promos,
    undefined,
    { forms: true },
  );
  // What taking a promotion out said, shown once its card has gone.
  const [removed, setRemoved] = useState<PromoChanged | null>(null);
  const { lost, onLost } = useLostBets(again);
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
            {page.log_unread !== null && (
              // Above every bet, since one of them may be placed already.
              <p className="error" role="alert">
                <Prose text={page.log_unread} />
              </p>
            )}
            <LostLines
              lost={lost}
              listed={(key) =>
                page.plays.find((play) => play.version === key) ??
                keyed(page.same_game).find((each) => each.key === key)?.pair
              }
              onLost={onLost}
            />
            <AddPromotion
              onAdded={() => {
                setRemoved(null);
                again();
              }}
              // The one added can be the one taken out, which is then on the page again.
              onLost={() => {
                setRemoved(null);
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
                      <LogPlay
                        key={play.version}
                        play={play}
                        onLost={onLost(play.version, play.bet)}
                      />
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
                    {keyed(page.same_game)
                      .filter(({ pair }) => pair.section === index)
                      .map(({ key, pair }) => (
                        <PriceCheck
                          key={key}
                          pair={pair}
                          readAt={readAt ?? 0}
                          again={again}
                          onLost={onLost(key, pair.pair)}
                        />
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

/**
 * The same-game parlays, each with its key on the page. New prices can list one under another
 * number, so it goes by its promotion and its name, and by its place among any that share both, as
 * when two teams meet twice.
 */
function keyed(pairs: SameGamePair[]): { key: string; pair: SameGamePair }[] {
  const names = pairs.map((pair) => `${pair.promotion}: ${pair.pair}`);
  return pairs.map((pair, at) => {
    const name = names[at] ?? "";
    const before = names.slice(0, at).filter((each) => each === name).length;
    return { key: `${name} ${String(before)}`, pair };
  });
}

type Checked =
  | { status: "idle" }
  | { status: "checking" }
  /** `at` is when it was asked for, as performance.now gives it. */
  | { status: "done"; check: SameGameCheck; at: number }
  | { status: "error"; message: string };

/** What takes the place of a check that no longer holds for the parlay the page now shows. */
export const CHANGED =
  "The prices, the promotion or the game's time changed since you checked this price. Check it again.";

/**
 * A form to type the price the app offers for one same-game parlay, what it is worth, and the
 * button that logs it once placed. `readAt` is when the page that lists it was asked for, and
 * `again` asks for it once more.
 *
 * New prices can change what a price is worth, and so can other terms of the promotion, as when
 * the file was changed elsewhere. A game that moved changes the command that logs the bet. So a
 * check goes once the page shows others than it was made against. What was typed stays, and so
 * does a form that was sent, until the price is checked again: what it said of a lost answer then
 * stays at the top of the page.
 */
function PriceCheck({
  pair,
  readAt,
  again,
  onLost,
}: {
  pair: SameGamePair;
  readAt: number;
  again: () => void;
  onLost: OnLost;
}) {
  const [price, setPrice] = useState("");
  const [checked, setChecked] = useState<Checked>({ status: "idle" });
  const id = `same-game-${String(pair.section)}-${String(pair.number)}`;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const typed = price.trim();
    if (typed === "") return;
    setChecked({ status: "checking" });
    const at = performance.now();
    get<SameGameCheck>(paths.promoSameGame, {
      promotion: pair.promotion,
      number: pair.number,
      price: typed,
      pair: pair.pair,
    }).then(
      (check) => {
        setChecked({ status: "done", check, at });
        // The service has other prices than the page shows, as read from another device.
        if (check.version !== pair.version) again();
        // In the log, it is no longer in doubt.
        if (check.logged !== null) onLost(null);
      },
      (error: unknown) => {
        const message = error instanceof Error ? error.message : "Something went wrong.";
        setChecked({ status: "error", message });
      },
    );
  }

  const checking = checked.status === "checking";
  const check = checked.status === "done" ? checked.check : null;
  // The later of the two holds: the check, or a page read again since. That goes for whether the
  // parlay is in the log, and for the prices.
  const readSince = checked.status === "done" && checked.at < readAt;
  const logged = check === null || readSince ? pair.logged : check.logged;
  const outdated = check !== null && readSince && check.version !== pair.version;
  const log = logged === null && check !== null ? check.log : null;
  return (
    <div className="price-check">
      <form onSubmit={submit}>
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
      </form>
      {checked.status === "error" && (
        <p className="error" role="alert">
          <Prose text={checked.message} />
        </p>
      )}
      {outdated && logged === null && <p role="status">{CHANGED}</p>}
      {check !== null && !outdated && (
        <div role="status">
          <Outline items={check.lines} />
          {log !== null && (
            <>
              <p>
                <Prose text={log.text} />
              </p>
              <pre>
                <code>{log.command}</code>
              </pre>
            </>
          )}
        </div>
      )}
      {logged !== null && <Lines lines={[logged]} soft />}
      {log !== null && (
        <LogForm
          id={`${id}-log`}
          opens="Log this bet"
          bet={pair.pair}
          report={log}
          outdated={outdated}
          onLost={onLost}
          send={(odds, stake) =>
            post<BetChanged>(paths.promoSameGameLog, {
              promotion: pair.promotion,
              number: pair.number,
              pair: pair.pair,
              odds,
              stake,
            })
          }
        />
      )}
    </div>
  );
}
