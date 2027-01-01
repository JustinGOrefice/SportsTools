import { useState } from "react";

import { address, paths, post } from "./api";
import { Lines, Loaded, Notes, Outline, PricesBar, Prose } from "./components";
import { LogForm, LostLines, useLostBets } from "./LogPlay";
import type { OnLost } from "./LogPlay";
import { go, links } from "./router";
import type { BetChanged, SmartBetsPage as SmartBets, ToLog } from "./types";
import { useReport } from "./useReport";

/**
 * Bets in one sport whose price beats the market's fair price. Opening the page, or choosing
 * another sport, shows what the prices last read for it allow. Prices are only read when the
 * button is pressed, and then only the sport's on screen. The notes always end with the
 * service's line on betting within your means, so they are always shown.
 *
 * Under each bet a button opens a form that adds it to the bet log once it is placed. It
 * records the bet and places nothing.
 */
export function SmartBetsPage({ sport }: { sport?: string }) {
  const { report, acting, actionError, act, again, missed } = useReport<SmartBets>(
    paths.smartBets,
    { sport },
    { forms: true },
  );
  // The version of the last bet logged here, under which a read after it that failed is said.
  const [last, setLast] = useState<string | null>(null);
  const { lost, onLost, onListed } = useLostBets();
  return (
    <main>
      <Loaded
        report={report}
        loading="Loading."
        back={
          sport === undefined ? undefined : { href: links.smartBets(), text: "Back to Smart bets" }
        }
      >
        {(page) => (
          <>
            <h1>{page.heading}</h1>
            <SportPicker page={page} />
            <PricesBar
              prices={page.prices}
              reading={acting}
              error={actionError}
              read={() => {
                // The sport the page shows, whose cost the button gives.
                act(address(paths.smartBetPrices, { sport: page.sport }));
              }}
            />
            <LostLines
              lost={lost}
              listed={(key) => page.to_log.find((bet) => bet.version === key)}
              onListed={onListed}
            />
            <Lines lines={page.summary} />
            <Outline
              items={page.bets}
              // Each card is keyed by its bet, so a form open under one stays with it when a new
              // read lists others.
              keyOf={(index) => page.to_log[index]?.version ?? index}
              after={(index) => {
                const bet = page.to_log[index];
                return (
                  bet && (
                    <LogSmartBet
                      sport={page.sport}
                      bet={bet}
                      onLogged={() => {
                        setLast(bet.version);
                        again();
                      }}
                      onLost={onLost(bet.version, bet.bet)}
                      missed={bet.version === last ? missed : null}
                    />
                  )
                );
              }}
            />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}

/** Chooses the sport the page shows. Each has prices and a cost of its own. */
function SportPicker({ page }: { page: SmartBets }) {
  return (
    <label className="week">
      Sport{" "}
      <select
        value={page.sport}
        onChange={(event) => {
          go(links.smartBets(event.target.value));
        }}
      >
        {page.sports.map((sport) => (
          <option key={sport.key} value={sport.key}>
            {sport.name}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * The button that logs one bet, or that it is in the log already. Once it is logged here the
 * page is read again, since the bet takes its share of what the other stakes can be, and what
 * was logged stays under it.
 */
function LogSmartBet({
  sport,
  bet,
  onLogged,
  onLost,
  missed,
}: {
  sport: string;
  bet: ToLog;
  onLogged: () => void;
  onLost: OnLost;
  /** Why the page could not be read again once this bet was logged. Null when it was. */
  missed: string | null;
}) {
  // Whether the bet was logged here, or is being: a read of the page can have it in the log before
  // the form has its answer, which then shows in the form all the same.
  const [here, setHere] = useState(false);
  if (bet.logged !== null && !here) return <Lines lines={[bet.logged]} soft />;
  return (
    <>
      <LogForm
        id={`log-bet-${bet.version}`}
        opens="Log this bet"
        bet={bet.bet}
        report={bet}
        hold
        onLost={onLost}
        send={async (odds, stake) => {
          setHere(true);
          try {
            const logged = await post<BetChanged>(paths.smartBetLog, {
              sport,
              version: bet.version,
              odds,
              stake,
            });
            onLogged();
            return logged;
          } catch (error: unknown) {
            setHere(false);
            throw error;
          }
        }}
      />
      {missed !== null && (
        <p className="error" role="alert">
          The stakes on this page were worked out before this bet was logged.{" "}
          <Prose text={missed} /> Load the page again before you place another.
        </p>
      )}
    </>
  );
}
