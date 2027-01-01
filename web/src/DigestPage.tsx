import { paths } from "./api";
import { Lines, Loaded, Notes, Prose, ReloadButton } from "./components";
import { links } from "./router";
import type { DigestPage as Digest } from "./types";
import { useReport } from "./useReport";

/**
 * This week's digest, whole, which a tap on its notification opens. The service works it out
 * when the page is opened, and its words are the service's, as `sportstools digest` prints
 * them. The page only lays them out, with a link to each league.
 */
export function DigestPage() {
  const { report, reloading, reload } = useReport<Digest>(paths.digest);
  return (
    <main>
      <div className="heading">
        <h1>Weekly digest</h1>
        <ReloadButton reloading={reloading} reload={reload} />
      </div>
      <Loaded report={report}>
        {(page) => (
          <>
            {page.title !== null && (
              <p>
                <strong>{page.title}</strong>
              </p>
            )}
            <p className={page.title === null ? undefined : "soft"}>
              <Prose text={page.about} />
            </p>
            <Lines lines={page.warnings} />
            {page.leagues.map((league) => (
              <section key={league.league_id}>
                <h2>
                  <a href={links.lineup(league.league_id)}>{league.name}</a>
                </h2>
                <p>
                  <Prose text={league.text} />
                </p>
              </section>
            ))}
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
