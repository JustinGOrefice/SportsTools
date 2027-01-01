import { useRef, useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Lines, Loaded, Notes, Outline, Prose } from "./components";
import { BookSelect, failure, Field, LOG_BOOKS, words } from "./forms";
import { plural } from "./format";
import { LogForm, LostLines, useLostBets } from "./LogPlay";
import type { OnLost } from "./LogPlay";
import type {
  BetChanged,
  CheckPricePage as CheckPrice,
  LogBook,
  PriceCheck,
  PriceMarket,
  PriceSport,
} from "./types";
import { useReport } from "./useReport";

// The page that says what a price in a sportsbook's app is worth, as `sportstools bets check`
// does. The service gives the markets and the boxes each needs, looks the game up, reads the
// other books' prices, and words the answer: this page only gathers what was typed. A refusal
// names its boxes by their labels, from FORM in src/sportstools/api/price_check.py. A label
// renamed here is renamed there too: tests/api/test_check_price.py fails until it is.

interface Draft {
  book: LogBook;
  sport: string;
  /** The market's place in the sport's list. */
  market: number;
  /** The market's own name, for a prop that is not one of the choices. */
  other: string;
  team: string;
  pick: string;
  player: string;
  line: string;
  price: string;
  day: string;
}

type Checking =
  | { status: "idle" }
  | { status: "checking" }
  /** `number` counts the answers, so that each one's form starts afresh. */
  | { status: "done"; check: PriceCheck; number: number }
  | { status: "error"; message: string };

/**
 * The price as the service takes it, with each field named as the option of `bets check` is. The
 * line and the price go as typed, so that a sign left out is asked for.
 */
function priceBody(draft: Draft, market: PriceMarket): Record<string, unknown> {
  return {
    book: draft.book,
    sport: draft.sport,
    market: market.key === "" ? draft.other.trim() : market.key,
    game: draft.team.trim(),
    kickoff: words(draft.day),
    pick: market.picks.length === 0 ? undefined : draft.pick,
    player: market.player ? words(draft.player) : undefined,
    point: market.line ? words(draft.line) : undefined,
    odds: draft.price.trim(),
  };
}

/** An example of a line in this market, and how an app's own way to show a player's reads here. */
function lineHint(market: PriceMarket): string {
  if (!market.player) return market.key === "totals" ? "Such as 44.5." : "With its sign, such as -6.5.";
  const whole = "Such as 24.5. An app's 25+ is over 24.5.";
  return market.key === "" ? `${whole} Leave it empty for a yes or no.` : whole;
}

/**
 * Checks a price typed in against the other books' prices. Opening the page reads nothing, and
 * nor does choosing a sport or a market: prices are read when the button is pressed, which says
 * the most it can cost. The notes always end with the service's line on betting within your
 * means, so it is always shown.
 *
 * What was typed stays after an answer, to check the next price on the same game. The answer goes
 * as soon as a box changes, since it is no longer about what the boxes say. Under it a button
 * opens a form that adds the bet to the bet log once it is placed. It places nothing.
 */
export function CheckPricePage() {
  const { report } = useReport<CheckPrice>(paths.checkPrice);
  return (
    <main>
      <Loaded report={report} loading="Loading.">
        {(page) => <PriceForm page={page} />}
      </Loaded>
    </main>
  );
}

function PriceForm({ page }: { page: CheckPrice }) {
  const [draft, setDraft] = useState<Draft>({
    // The one book here whose prices no other page reads, so the likeliest to be typed in.
    book: "fanatics",
    sport: page.sports[0]?.key ?? "",
    market: 0,
    other: "",
    team: "",
    pick: "",
    player: "",
    line: "",
    price: "",
    day: "",
  });
  const [checking, setChecking] = useState<Checking>({ status: "idle" });
  // Whether the bet is being sent to the log. The boxes wait for it, as a change to one takes the
  // form under the answer away, and with it what the service says of the bet.
  const [logging, setLogging] = useState(false);
  const { lost, onLost, onListed } = useLostBets();
  // Counts the checks and the changes to the boxes, so that an answer to what the boxes no longer
  // say is dropped.
  const asked = useRef(0);

  const sport = page.sports.find((each) => each.key === draft.sport);
  const market = sport?.markets[draft.market];
  const checked = checking.status === "done" ? checking.check : null;

  function change(changes: Partial<Draft>) {
    asked.current += 1;
    setDraft((now) => ({ ...now, ...changes }));
    setChecking({ status: "idle" });
  }

  /** Another market, whose side, line and price start empty, as the last ones were not its own. */
  function choose(changes: Pick<Draft, "market"> & Partial<Draft>) {
    change({ pick: "", line: "", price: "", ...changes });
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (market === undefined || checking.status === "checking") return;
    asked.current += 1;
    const number = asked.current;
    setChecking({ status: "checking" });
    post<PriceCheck>(paths.checkPrice, priceBody(draft, market)).then(
      (check) => {
        if (asked.current === number) setChecking({ status: "done", check, number });
      },
      (error: unknown) => {
        if (asked.current === number) setChecking({ status: "error", message: failure(error) });
      },
    );
  }

  return (
    <>
      <h1>{page.heading}</h1>
      <Lines lines={page.lines} soft />
      <form className="bet-form" aria-label={page.heading} onSubmit={submit}>
        <fieldset className="boxes" disabled={logging}>
          <Boxes page={page} draft={draft} market={market} change={change} choose={choose} />
          <CheckButton market={market} ready={page.can_check} busy={checking.status === "checking"} />
        </fieldset>
      </form>
      {checking.status === "error" && (
        <p className="error" role="alert">
          <Prose text={checking.message} />
        </p>
      )}
      <LostLines
        lost={lost}
        listed={(key) => (checked?.to_log?.version === key ? checked.to_log : undefined)}
        onListed={onListed}
      />
      {checking.status === "done" && (
        <Answer
          // A new answer starts its own form, so a stake left in the last one is never logged.
          key={checking.number}
          check={checking.check}
          onLost={onLost}
          onLogging={setLogging}
        />
      )}
      <Notes notes={checked?.notes ?? page.notes} />
    </>
  );
}

/** The button, with the most a check in this market can cost. */
function CheckButton({
  market,
  ready,
  busy,
}: {
  market: PriceMarket | undefined;
  /** Whether the service can read prices at all. */
  ready: boolean;
  busy: boolean;
}) {
  const cost = market === undefined ? "" : ` (at most ${plural(market.credits, "credit", "credits")})`;
  return (
    <p>
      <button type="submit" disabled={busy || !ready} aria-busy={busy}>
        {busy ? "Checking…" : `Check this price${cost}`}
      </button>
    </p>
  );
}

/** What the price is worth, in the service's words, with the form that logs the bet. */
function Answer({
  check,
  onLost,
  onLogging,
}: {
  check: PriceCheck;
  onLost: (key: string, bet: string) => OnLost;
  /** Told when the bet is sent to the log, and when its answer is in. */
  onLogging: (sent: boolean) => void;
}) {
  const bet = check.to_log;
  return (
    <>
      <div role="status">
        <Outline items={[check.answer]} />
      </div>
      {bet !== null && bet.logged !== null && <Lines lines={[bet.logged]} soft />}
      {bet !== null && bet.logged === null && (
        <LogForm
          id="log-checked"
          opens="Log this bet"
          bet={bet.bet}
          report={bet}
          onLost={onLost(bet.version, bet.bet)}
          send={(odds, stake) => {
            onLogging(true);
            return post<BetChanged>(paths.checkPriceLog, { bet: bet.takes, odds, stake }).finally(
              () => {
                onLogging(false);
              },
            );
          }}
        />
      )}
    </>
  );
}

/** The form's boxes: those every price needs, and those of the market chosen. */
function Boxes({
  page,
  draft,
  market,
  change,
  choose,
}: {
  page: CheckPrice;
  draft: Draft;
  market: PriceMarket | undefined;
  change: (changes: Partial<Draft>) => void;
  choose: (changes: Pick<Draft, "market"> & Partial<Draft>) => void;
}) {
  /** A box for one field, with its hint tied to it when it has one. */
  function text(name: "team" | "other" | "player" | "line" | "price" | "day", type = "text") {
    const id = `price-${name}`;
    return (
      <input
        id={id}
        type={type}
        aria-describedby={`${id}-hint`}
        autoComplete="off"
        value={draft[name]}
        onChange={(event) => {
          change({ [name]: event.target.value });
        }}
      />
    );
  }

  return (
    <>
      <Field id="price-book" label="Book">
        <BookSelect
          id="price-book"
          books={LOG_BOOKS}
          value={draft.book}
          onPick={(book) => {
            change({ book });
          }}
        />
      </Field>
      <Field id="price-sport" label="Sport">
        <select
          id="price-sport"
          value={draft.sport}
          onChange={(event) => {
            const sport = event.target.value;
            choose({ sport, market: 0, other: "", team: "", player: "", day: "" });
          }}
        >
          {page.sports.map((sport) => (
            <option key={sport.key} value={sport.key}>
              {sport.name}
            </option>
          ))}
        </select>
      </Field>
      <MarketSelect
        sport={page.sports.find((each) => each.key === draft.sport)}
        value={draft.market}
        onPick={(place) => {
          choose({ market: place });
        }}
      />
      {market?.key === "" && (
        <Field
          id="price-other"
          label="Market name"
          hint="The odds provider's, such as player_pass_yds."
        >
          {text("other")}
        </Field>
      )}
      <Field
        id="price-team"
        label="Team"
        hint={
          market?.picks.length === 0
            ? "The one the bet is on, by part of its name, such as chiefs."
            : "Either team in the game, by part of its name, such as chiefs."
        }
      >
        {text("team")}
      </Field>
      {market?.player === true && (
        <Field id="price-player" label="Player" hint="The name, or a part only one player has.">
          {text("player")}
        </Field>
      )}
      {market !== undefined && market.picks.length > 0 && (
        <Field id="price-pick" label="Pick">
          <select
            id="price-pick"
            value={draft.pick}
            onChange={(event) => {
              change({ pick: event.target.value });
            }}
          >
            <option value="">Choose</option>
            {market.picks.map((pick) => (
              <option key={pick} value={pick}>
                {pick}
              </option>
            ))}
          </select>
        </Field>
      )}
      {market?.line === true && (
        <Field id="price-line" label="Line" hint={lineHint(market)}>
          {text("line")}
        </Field>
      )}
      <Field
        id="price-price"
        label="Price"
        hint="American odds with their sign, such as -110 or +150, before any boost."
      >
        {text("price")}
      </Field>
      <Field id="price-day" label="Day of the game" hint="Only for a later game than the next one.">
        {text("day", "date")}
      </Field>
    </>
  );
}

function MarketSelect({
  sport,
  value,
  onPick,
}: {
  sport: PriceSport | undefined;
  value: number;
  onPick: (place: number) => void;
}) {
  return (
    <Field id="price-market" label="Market">
      <select
        id="price-market"
        value={value}
        onChange={(event) => {
          onPick(Number(event.target.value));
        }}
      >
        {(sport?.markets ?? []).map((market, place) => (
          <option key={place} value={place}>
            {market.name}
          </option>
        ))}
      </select>
    </Field>
  );
}
