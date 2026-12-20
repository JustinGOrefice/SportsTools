import { useState } from "react";

import { paths } from "./api";
import { AddBet, SettleBet } from "./BetForms";
import { ClosingPrices } from "./ClosingPrices";
import { Lines, Loaded, Notes, Outline, Prose } from "./components";
import { MatchBet, NamePlayer } from "./MatchForms";
import { go, links } from "./router";
import type { BetsTab } from "./router";
import type { BankrollPage, BetChanged, BetItem, BetsPage as Bets, SummaryPage } from "./types";
import { useReport } from "./useReport";

// The bet log is read as the service finds it. A bet can be added to it, an open one
// matched to its game, given its player and settled, and the closing prices due read, as the
// `bets add`, `bets link`, `bets leg`, `bets player`, `bets settle` and `bets close` commands
// do. Everything else about the log, such as a correction, stays with the command line.

/** What the service said a change to a bet did, in the bet's place. */
function Said({ changed }: { changed: BetChanged }) {
  return (
    <div role="status">
      <Outline items={changed.lines} />
    </div>
  );
}

function BetList({ bets, changed }: { bets: BetItem[]; changed: () => void }) {
  const [openOnly, setOpenOnly] = useState(false);
  // What settling each bet here said, by its number. A bet settled here stays in view with
  // it, even among the open bets, until the page is left.
  const [settled, setSettled] = useState<Map<number, BetChanged>>(new Map());
  // What matching each bet, or a parlay's latest leg, to its game, or naming its player,
  // said, by its number, kept in view above its forms until the page is left.
  const [matched, setMatched] = useState<Map<number, BetChanged>>(new Map());
  const shown = openOnly ? bets.filter((bet) => bet.open || settled.has(bet.id)) : bets;

  function after(index: number) {
    const bet = shown[index];
    if (bet === undefined) return null;
    const said = settled.get(bet.id);
    if (said !== undefined) return <Said changed={said} />;
    if (!bet.open) return null;
    const { id } = bet;
    const linked = matched.get(id);
    const told = (answer: BetChanged) => {
      setMatched((now) => new Map(now).set(id, answer));
      changed();
    };
    return (
      <>
        {linked !== undefined && <Said changed={linked} />}
        {bet.match !== null && <MatchBet betId={bet.id} match={bet.match} onMatched={told} />}
        {bet.name_player && <NamePlayer betId={bet.id} onNamed={told} />}
        <SettleBet
          betId={bet.id}
          onSettled={(answer) => {
            setSettled((now) => new Map(now).set(bet.id, answer));
            changed();
          }}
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

function LogTab() {
  const { report, again } = useReport<Bets>(paths.bets);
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
          <AddBet onAdded={again} />
          <Outline items={page.sections} />
          {page.open !== null && (
            <p>
              <Prose text={page.open} />
            </p>
          )}
          {page.closing !== null && <ClosingPrices closing={page.closing} onRead={again} />}
          {page.bets.length > 0 && <BetList bets={page.bets} changed={again} />}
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
