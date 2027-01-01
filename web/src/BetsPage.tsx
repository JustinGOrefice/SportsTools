import { useState } from "react";

import { paths } from "./api";
import { AddBet, SettleBet } from "./BetForms";
import { ClosingPrices } from "./ClosingPrices";
import { Lines, Loaded, Notes, Outline, Prose } from "./components";
import { CorrectBet } from "./CorrectBet";
import { MatchBet, NamePlayer } from "./MatchForms";
import { RemoveBet } from "./RemoveBet";
import { go, links } from "./router";
import type { BetsTab } from "./router";
import type { BankrollPage, BetChanged, BetItem, BetsPage as Bets, SummaryPage } from "./types";
import { useReport } from "./useReport";

// The bet log is read as the service finds it. A bet can be added to it, an open one
// matched to its game, given its player and settled, a settled one's result changed, any
// bet's details corrected, any bet logged by mistake removed, and the closing prices due
// read, as the `bets add`, `bets link`, `bets leg`, `bets player`, `bets settle`, `bets edit`,
// `bets remove` and `bets close` commands do. A bet matched, named, corrected or removed, or
// a result changed, keeps its earlier row in the log's history, which the service says.
// Everything else about the log, such as importing a file of bets, stays with the command line.

/** What the service said a change to a bet did, in the bet's place. */
function Said({ changed }: { changed: BetChanged }) {
  return (
    <div role="status">
      <Outline items={changed.lines} />
    </div>
  );
}

/**
 * A bet's settling, change of result, correction or removal the service refused: the bet it
 * was for, and what the service said.
 */
interface Refused {
  betId: number;
  message: string;
}

function BetList({
  bets,
  said,
  changed,
  lost,
  removed,
  refused,
}: {
  bets: BetItem[];
  // What the latest change made to each bet here said, by its number, shown above its forms:
  // matching it, or a parlay's latest leg, to its game, naming its player, settling it,
  // changing its result or correcting it.
  said: ReadonlyMap<number, BetChanged>;
  changed: (betId: number, answer: BetChanged) => void;
  // The answer to a change was lost, so that the bet may have changed all the same.
  lost: (betId: number) => void;
  removed: (said: BetChanged) => void;
  refused: (refusal: Refused) => void;
}) {
  const [openOnly, setOpenOnly] = useState(false);
  // The bets settled here, which no longer need a closing price. Nothing asks for a game or a
  // player under one, even when reading the log again fails and it still shows as open.
  const [settled, setSettled] = useState<Set<number>>(new Set());
  // A bet that was open when it was settled or corrected here, or when settling, correcting
  // or removing it was refused here, stays among the open bets until the page is left, so
  // what the service said stays in view under it when it now shows as settled elsewhere.
  const [keptHere, setKeptHere] = useState<Set<number>>(new Set());
  // The bets removed here. Nothing more is offered under one, even when reading the log
  // again fails and its card stays until the page is next read.
  const [gone, setGone] = useState<Set<number>>(new Set());
  const shown = openOnly ? bets.filter((bet) => bet.open || keptHere.has(bet.id)) : bets;

  // Under every bet, open or settled: what the service said of it last, what it still needs,
  // then the form that settles it or changes its result, the one that corrects it, and the
  // button that removes it. The settle form stays in one place whether the bet is open or
  // not, and so does the one that corrects it, so what the service said when it was refused
  // stays in view once the page shows the bet settled meanwhile. Once the bet has gone from
  // the log, what was refused shows above the list instead, as a removal refused does.
  function after(index: number) {
    const bet = shown[index];
    if (bet === undefined || gone.has(bet.id)) return null;
    const { id } = bet;
    const last = said.get(id);
    const keep = () => {
      if (bet.open) setKeptHere((now) => new Set(now).add(id));
    };
    const told = (answer: BetChanged) => {
      changed(id, answer);
    };
    const inDoubt = () => {
      lost(id);
    };
    const turnedDown = (message: string, answerLost: boolean) => {
      keep();
      if (answerLost) inDoubt();
      refused({ betId: id, message });
    };
    return (
      <>
        {last !== undefined && <Said changed={last} />}
        {bet.open && !settled.has(id) && (
          <>
            {bet.match !== null && (
              <MatchBet betId={id} match={bet.match} onMatched={told} onLost={inDoubt} />
            )}
            {bet.name_player && <NamePlayer betId={id} onNamed={told} onLost={inDoubt} />}
          </>
        )}
        <SettleBet
          betId={id}
          version={bet.version}
          settled={bet.settled}
          onSettled={(answer) => {
            setSettled((now) => new Set(now).add(id));
            keep();
            told(answer);
          }}
          onRefused={turnedDown}
        />
        <CorrectBet
          betId={id}
          version={bet.version}
          details={bet.details}
          settled={bet.settled !== null}
          onCorrected={(answer) => {
            keep();
            told(answer);
          }}
          onRefused={turnedDown}
        />
        <RemoveBet
          betId={id}
          version={bet.version}
          onRemoved={(answer) => {
            setGone((now) => new Set(now).add(id));
            removed(answer);
          }}
          onRefused={turnedDown}
        />
      </>
    );
  }

  return (
    <section>
      <div className="heading">
        <h2>Bets</h2>
        <div className="choice" role="group" aria-label="Which bets to show">
          <button
            type="button"
            aria-pressed={!openOnly}
            onClick={() => {
              setOpenOnly(false);
            }}
          >
            All
          </button>
          <button
            type="button"
            aria-pressed={openOnly}
            onClick={() => {
              setOpenOnly(true);
            }}
          >
            Open
          </button>
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="soft">No open bets.</p>
      ) : (
        // Each card is keyed by its bet, so a result picked under one bet stays with it when
        // a new bet goes in above it or the Open filter changes what is shown.
        <Outline
          items={shown.map((bet) => bet.item)}
          after={after}
          keyOf={(index) => shown[index]?.id ?? `at ${String(index)}`}
        />
      )}
    </section>
  );
}

/** The numbers of the bets the page shows as open. */
function openIn(page: Bets): number[] {
  return page.bets.filter((bet) => bet.open).map((bet) => bet.id);
}

function LogTab() {
  const { report, again, readAt } = useReport<Bets>(paths.bets, undefined, { forms: true });
  // What the latest change made to each bet here said, by its number, kept in view until the
  // page is left. Only the latest shows, since a later change can make what an earlier one
  // said untrue, also one whose answer was lost, which may have gone through. Reading closing
  // prices here does too, of an open bet told how to get one.
  const [said, setSaid] = useState<ReadonlyMap<number, BetChanged>>(new Map());
  const unsay = (betIds: number[]) => {
    setSaid((now) => new Map([...now].filter(([betId]) => !betIds.includes(betId))));
  };
  // What removing a bet said, shown once its card has gone, even when it was the last.
  const [removed, setRemoved] = useState<BetChanged | null>(null);
  // A bet's settling, change of result, correction or removal refused. It shows under the
  // bet's card, and here once the card has gone, as when the bet was removed elsewhere before
  // the button was pressed. A bet added, removed or changed here since clears it.
  const [refused, setRefused] = useState<Refused | null>(null);
  return (
    <Loaded report={report} loading="Loading.">
      {(page) => (
        <>
          <h1>{page.heading}</h1>
          {page.notice !== null && (
            <p>
              <Prose text={page.notice} />
            </p>
          )}
          <AddBet
            readAt={readAt}
            onAdded={() => {
              setRemoved(null);
              setRefused(null);
              again();
            }}
          />
          <Outline items={page.sections} />
          {page.open !== null && (
            <p>
              <Prose text={page.open} />
            </p>
          )}
          {page.closing !== null && (
            <ClosingPrices
              closing={page.closing}
              onRead={() => {
                unsay(openIn(page));
                again();
              }}
              onLost={() => {
                unsay(openIn(page));
              }}
            />
          )}
          {removed !== null && <Said changed={removed} />}
          {refused !== null && !page.bets.some((bet) => bet.id === refused.betId) && (
            <p className="error" role="alert">
              <Prose text={refused.message} />
            </p>
          )}
          {page.bets.length > 0 && (
            <BetList
              bets={page.bets}
              said={said}
              changed={(betId, answer) => {
                setSaid((now) => new Map(now).set(betId, answer));
                // A refusal before a change made here is out of date, so it is not shown
                // above the list should its bet leave the log later.
                setRefused(null);
                again();
              }}
              lost={(betId) => {
                unsay([betId]);
              }}
              removed={(answer) => {
                setRemoved(answer);
                setRefused(null);
                again();
              }}
              refused={(refusal) => {
                setRefused(refusal);
                again();
              }}
            />
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

function BankrollTab() {
  const { report } = useReport<BankrollPage>(paths.bankroll);
  return (
    <>
      <h1>Bankroll</h1>
      <Loaded report={report} loading="Loading.">
        {(page) => (
          <>
            {page.notice !== null && (
              <p>
                <Prose text={page.notice} />
              </p>
            )}
            <Outline items={page.sections} />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </>
  );
}

function YearPicker({ page }: { page: SummaryPage }) {
  // The year shown is always on the list, even when the log holds no bet from it.
  const years = page.years.includes(page.year)
    ? page.years
    : [...page.years, page.year].sort((a, b) => a - b);
  return (
    <label className="week">
      Year{" "}
      <select
        value={page.year}
        onChange={(event) => {
          go(links.year(Number(event.target.value)));
        }}
      >
        {years.map((year) => (
          <option key={year} value={year}>
            {year}
          </option>
        ))}
      </select>
    </label>
  );
}

function YearTab({ year }: { year: number | undefined }) {
  const { report } = useReport<SummaryPage>(paths.summary, { year });
  return (
    <Loaded
      report={report}
      loading="Loading."
      back={year === undefined ? undefined : { href: links.year(), text: "Show this year" }}
    >
      {(page) => {
        const [title, ...rest] = page.title;
        return (
          <>
            <h1>{title ?? "The year's results"}</h1>
            <Lines lines={rest} soft />
            <YearPicker page={page} />
            <Outline items={page.sections} />
            <Lines lines={page.remarks} />
            <Notes notes={page.notes} />
          </>
        );
      }}
    </Loaded>
  );
}

const TABS: [BetsTab, string, string][] = [
  ["log", "Log", links.bets],
  ["bankroll", "Bankroll", links.bankroll],
  ["year", "Year", links.year()],
];

export function BetsPage({ tab, year }: { tab: BetsTab; year?: number }) {
  return (
    <main>
      <nav className="tabs" aria-label="Bets">
        {TABS.map(([name, label, href]) => (
          <a key={name} href={href} aria-current={tab === name ? "page" : undefined}>
            {label}
          </a>
        ))}
      </nav>
      {tab === "log" && <LogTab />}
      {tab === "bankroll" && <BankrollTab />}
      {tab === "year" && <YearTab year={year} />}
    </main>
  );
}
