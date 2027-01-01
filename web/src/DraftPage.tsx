import { paths } from "./api";
import { DataTable, Lines, Loaded, Notes, Prose, ReloadButton } from "./components";
import { links } from "./router";
import type { Draft, DraftPage as Drafts, LeagueDrafts } from "./types";
import { useFollow, useReport } from "./useReport";

// How many more of the players still there the link under them lists.
const MORE = 15;

/** Picks made in a draft, one to a line, under their title. */
function Picks({ title, picks }: { title: string; picks: string[] }) {
  if (picks.length === 0) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul>
        {picks.map((pick) => (
          <li key={pick}>
            <Prose text={pick} />
          </li>
        ))}
      </ul>
    </>
  );
}

/** One draft as it stands: whose pick it is, the picks made last, who is left and your picks. */
function DraftSection({ draft }: { draft: Draft }) {
  const shown = draft.best?.rows.length ?? 0;
  const left = draft.best === null ? 0 : Math.min(MORE, draft.valued - shown);
  return (
    <section className="draft" aria-label={draft.status}>
      {/* Read out as it changes, so a screen reader hears whose pick it is. */}
      <div className={draft.on_the_clock ? "card changed" : "card"} role="status">
        <p>
          <strong>
            <Prose text={draft.status} />
          </strong>
        </p>
        <Lines lines={draft.clock} />
      </div>
      <Picks title={draft.latest_title} picks={draft.latest} />
      {draft.best !== null && (
        <>
          <h3>{draft.best_title}</h3>
          <DataTable table={draft.best} label={draft.best_title} className="values ranked" />
        </>
      )}
      {left > 0 && (
        <p>
          <a href={links.draft(shown + left)}>Show {left} more</a>
        </p>
      )}
      <Lines lines={draft.left_out} soft />
      <Picks title={draft.yours_title} picks={draft.yours} />
    </section>
  );
}

/** One league's drafts, or why none is followed, under a link to its players' values. */
function LeagueSection({ found }: { found: LeagueDrafts }) {
  const { league } = found;
  return (
    <section>
      <h2>
        <a href={links.values(league.league_id)}>{league.name}</a>
      </h2>
      {league.team_name !== null && <p className="soft">{league.team_name}</p>}
      {found.reason !== null && (
        <p>
          <Prose text={found.reason} />
        </p>
      )}
      <Lines lines={found.lead} soft />
      {found.drafts.map((draft) => (
        <DraftSection key={draft.draft_id} draft={draft} />
      ))}
      <Lines lines={found.unordered} />
    </section>
  );
}

/**
 * Each league's drafts that are not over: whose pick it is and the best players still there. The
 * words are the service's, as `sportstools draft` prints them; the page lays them out, and reads
 * them again for as long and as often as the service says. A read that fails leaves the drafts on
 * screen as they were, says why, and is tried again.
 */
export function DraftPage({ top }: { top?: number }) {
  const { report, reloading, reload, look, missed } = useReport<Drafts>(
    paths.draft,
    { top },
    { keep: true },
  );
  useFollow(report.status === "ready" ? report.data.again : null, look);
  return (
    <main>
      <div className="heading">
        <h1>Draft</h1>
        <ReloadButton reloading={reloading} reload={reload} />
      </div>
      <Loaded report={report}>
        {(page) => (
          <>
            {missed !== null && (
              <p className="error" role="alert">
                <Prose text={missed} />
              </p>
            )}
            <Lines lines={[page.following, page.read]} soft />
            {page.leagues.map((found) => (
              <LeagueSection key={found.league.league_id} found={found} />
            ))}
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
