import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Lines, Outline, Prose } from "./components";
import { failure, Field, figure, wasLost } from "./forms";
import { links } from "./router";
import type { BetChanged, Play } from "./types";

// The form under a promotion's best play, under its hedge, under a same-game parlay whose price
// was checked, under a smart bet and under a price checked on a page of its own, that adds the bet
// to the bet log once the owner has placed it by hand. It starts from the report's price and
// stake, for the owner to change to what the sportsbook's app gave, and only sends what the boxes
// hold: the service works the bet out again, or finds the game of the one a check named, logs it
// with what its promotion adds, and says in the engine's words what was logged or why it was not.
// It places no bet.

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

/**
 * Told what a form says of its bet: the message when its answer was lost, what was logged, and
 * null once nothing is in doubt, as when the form was closed. `gone` is whether the form has left
 * the page, and what it says with it.
 */
export type OnLost = (said: string | BetChanged | null, gone?: boolean) => void;

/** A bet whose form lost its answer, or was gone when the answer came. */
interface LostBet {
  /** Its key on the page, and its name. */
  key: string;
  bet: string;
  /** What the form said of the loss, or what the service said was logged. */
  said: string | BetChanged;
  /** Whether that form has left the page. */
  gone: boolean;
}

/**
 * The bets here whose forms lost their answers, or had them once they were gone, for `LostLines`
 * to show. `onLost` gives the form of the bet with this key and name what it tells. What was
 * logged shows in the form, so it is kept only when that is gone. Then the page may still offer
 * the bet, so `again` reads it once more, where the page is not read after each bet logged.
 * `onListed` lets go of what is kept of a bet, once the page lists it as in the log.
 */
export function useLostBets(again?: () => void): {
  lost: LostBet[];
  onLost: (key: string, bet: string) => OnLost;
  onListed: (key: string) => void;
} {
  const [lost, setLost] = useState<LostBet[]>([]);
  const onLost = (key: string, bet: string) => (said: string | BetChanged | null, gone = false) => {
    const logged = typeof said === "object" && said !== null;
    setLost((now) => {
      const held = now.find((each) => each.key === key)?.said;
      // The service logs a bet once, so one known to be logged is not in doubt again, and a
      // later form for it that is closed takes nothing back.
      if (!logged && typeof held === "object") return now;
      const others = now.filter((each) => each.key !== key);
      return said === null || (logged && !gone) ? others : [...others, { key, bet, said, gone }];
    });
    if (logged && gone) again?.();
  };
  const onListed = (key: string) => {
    setLost((now) => now.filter((each) => each.key !== key));
  };
  return { lost, onLost, onListed };
}

/** A `LostLine` for each bet kept. `listed` finds a bet by its key as the page lists it. */
export function LostLines({
  lost,
  listed,
  onListed,
}: {
  lost: LostBet[];
  listed: (key: string) => { logged: string | null } | undefined;
  onListed: (key: string) => void;
}) {
  return lost.map((each) => (
    <LostLine
      key={each.key}
      lost={each}
      listed={listed(each.key)}
      onLogged={() => {
        onListed(each.key);
      }}
    />
  ));
}

/**
 * What a form said when its answer was lost, once the form is gone: with its bet, as when new
 * prices came or its game began, or because the price was checked again. The bet may be in the
 * log all the same. Or what was logged, when the answer came only then. `listed` is the bet as
 * the page lists it. Once that says it is in the log nothing is left to say, and `onLogged` is
 * called.
 */
function LostLine({
  lost,
  listed,
  onLogged,
}: {
  lost: LostBet;
  listed: { logged: string | null } | undefined;
  onLogged: () => void;
}) {
  const logged = listed !== undefined && listed.logged !== null;
  useEffect(() => {
    if (logged) onLogged();
  }, [logged, onLogged]);
  if (logged) return null;
  if (typeof lost.said === "object") return <Logged said={lost.said} />;
  if (listed !== undefined && !lost.gone) return null;
  return (
    <p className="error" role="alert">
      <strong>{lost.bet}</strong>: <Prose text={lost.said} />{" "}
      {listed === undefined ? "This page no longer lists the bet, so look" : "Look"} for it on the{" "}
      <a href={links.bets}>Bets page</a>.
    </p>
  );
}

/** What the service said was logged. */
function Logged({ said }: { said: BetChanged }) {
  return (
    <div role="status">
      <Outline items={said.lines} />
    </div>
  );
}

/** The button that logs one recommended bet, or that it is in the log already. */
export function LogPlay({ play, onLost }: { play: Play; onLost: OnLost }) {
  if (play.logged !== null) return <Lines lines={[play.logged]} soft />;
  return (
    <LogForm
      id={`log-play-${String(play.section)}-${play.kind}`}
      opens={OPENS[play.kind]}
      bet={play.bet}
      report={play}
      hold
      onLost={onLost}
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
 * was logged stays, so one press cannot become two bets. `onLost` is told what the form says when
 * its answer was lost, for the page to keep should the form go, and what was logged.
 */
export function LogForm({
  id,
  opens,
  bet,
  report,
  hold = false,
  outdated = false,
  onLost,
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
  /**
   * Whether the report is out of date, as once new prices came. Then only a form that was sent
   * stays, with what was typed and what it says.
   */
  outdated?: boolean;
  onLost: OnLost;
  send: (odds: Typed, stake: Typed) => Promise<BetChanged>;
}) {
  const [asking, setAsking] = useState(false);
  const [opened, setOpened] = useState(report);
  const shown = hold ? opened : report;
  // What was typed, or null for a box not touched, which shows the report's figure.
  const [odds, setOdds] = useState<string | null>(null);
  const [stake, setStake] = useState<string | null>(null);
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  // What this form says while its bet is in doubt, and whether it is still on the page.
  const doubt = useRef<string | null>(null);
  const here = useRef(true);
  const tell = useRef(onLost);
  useEffect(() => {
    tell.current = onLost;
  });
  // A layout effect ends as the form is taken off the page. The end of a plain effect comes a
  // moment later, and an answer in between would be told to a form that nobody sees.
  useLayoutEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
      if (doubt.current !== null) tell.current(doubt.current, true);
    };
  }, []);

  function close() {
    setAsking(false);
    setOdds(null);
    setStake(null);
    setSending({ status: "idle" });
    // One opened anew, and not sent, leaves what another said of the same bet.
    if (doubt.current === null) return;
    doubt.current = null;
    onLost(null);
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending({ status: "sending" });
    send(figure(odds ?? shown.odds) ?? null, figure(stake ?? shown.stake) ?? null).then(
      (logged) => {
        setSending({ status: "done", logged });
        doubt.current = null;
        onLost(logged, !here.current);
      },
      (error: unknown) => {
        const message = failure(error);
        setSending({ status: "error", message });
        if (!wasLost(error)) return;
        doubt.current = message;
        onLost(message, !here.current);
      },
    );
  }

  if (sending.status === "done") return <Logged said={sending.logged} />;
  if (outdated && sending.status === "idle") return null;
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
