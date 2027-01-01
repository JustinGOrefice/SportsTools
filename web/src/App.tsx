import { AlertsPage } from "./AlertsPage";
import { paths } from "./api";
import { BacktestPage } from "./BacktestPage";
import { Prose } from "./components";
import { BetsPage } from "./BetsPage";
import { CheckPricePage } from "./CheckPricePage";
import { Dashboard } from "./Dashboard";
import { DigestPage } from "./DigestPage";
import { DraftPage } from "./DraftPage";
import { ExposurePage } from "./ExposurePage";
import { LeaguePage } from "./LeaguePage";
import { useLogin } from "./login";
import { LoginPage } from "./LoginPage";
import { PromosPage } from "./PromosPage";
import { ReviewPage } from "./ReviewPage";
import { links, parse, useHash } from "./router";
import type { Route } from "./router";
import { SettingsPage } from "./SettingsPage";
import { SmartBetsPage } from "./SmartBetsPage";
import type { Notice } from "./types";
import { useFollow, useReport } from "./useReport";

// How soon the notice is asked for again while the service has not given it.
const NOTICE_SECONDS = 5;

function Page({ route }: { route: Route }) {
  switch (route.page) {
    case "dashboard":
      return <Dashboard week={route.week} />;
    case "alerts":
      return <AlertsPage week={route.week} />;
    case "digest":
      // The key starts the page afresh when a tap on a week's notification comes to an app
      // left open on the last week's digest.
      return <DigestPage key={route.week} />;
    case "league":
      // The key starts the page afresh when the league or the tab changes.
      return (
        <LeaguePage
          key={`${route.leagueId}/${route.tab}`}
          leagueId={route.leagueId}
          tab={route.tab}
          week={route.week}
          picks={route.picks}
          top={route.top}
        />
      );
    case "exposure":
      return <ExposurePage week={route.week} />;
    case "draft":
      return <DraftPage top={route.top} />;
    case "review":
      return (
        <ReviewPage tab={route.tab} season={route.season} week={route.week} league={route.league} />
      );
    case "promos":
      return <PromosPage />;
    case "smart-bets":
      // The key starts the page afresh when the sport changes, so a read of one sport's prices
      // still on its way is never shown as another's.
      return <SmartBetsPage key={route.sport} sport={route.sport} />;
    case "check-price":
      return <CheckPricePage />;
    case "bets":
      return <BetsPage tab={route.tab} year={route.year} />;
    case "backtest":
      return <BacktestPage />;
    case "settings":
      return <SettingsPage />;
    case "unknown":
      return (
        <main>
          <h1>Page not found</h1>
          <p>
            <a href={links.dashboard()}>Back to your leagues</a>
          </p>
        </main>
      );
  }
}

/**
 * The notice under every page. Its words are the service's, so until the service answers
 * there is nothing to show. It is asked for when the app opens. An app opened while the
 * service was away asks again until it has the notice, as its pages load once the service is
 * back.
 */
function NoticeFooter() {
  const { report, look } = useReport<Notice>(paths.notice);
  useFollow(report.status === "error" ? NOTICE_SECONDS : null, look);
  if (report.status !== "ready") return null;
  return (
    <footer className="notice soft">
      {report.data.lines.map((line) => (
        <p key={line}>
          <Prose text={line} />
        </p>
      ))}
    </footer>
  );
}

export function App() {
  const route = parse(useHash());
  const login = useLogin();
  // A week chosen on a page that has one is kept on the way to the others.
  const week =
    route.page === "dashboard" ||
    route.page === "alerts" ||
    route.page === "league" ||
    route.page === "exposure"
      ? route.week
      : undefined;
  const pages: [Route["page"], string, string][] = [
    ["dashboard", "Leagues", links.dashboard(week)],
    ["alerts", "Alerts", links.alerts(week)],
    ["exposure", "Exposure", links.exposure(week)],
    ["draft", "Draft", links.draft()],
    ["promos", "Promotions", links.promos],
    ["smart-bets", "Smart bets", links.smartBets()],
    ["check-price", "Check a price", links.checkPrice],
    ["bets", "Bets", links.bets],
    ["review", "Review", links.review()],
    ["backtest", "Backtest", links.backtest],
    ["settings", "Settings", links.settings],
  ];
  return (
    <>
      <header className="bar">
        <a className="brand" href={links.dashboard()}>
          SportsTools
        </a>
        {login.out === null && (
          <nav aria-label="Main">
            {pages.map(([page, label, href]) => (
              <a key={page} href={href} aria-current={route.page === page ? "page" : undefined}>
                {label}
              </a>
            ))}
          </nav>
        )}
      </header>
      {login.out === null ? (
        // Each login starts the page afresh, so it asks the service again.
        <Page key={login.logins} route={route} />
      ) : (
        <LoginPage text={login.out} onLoggedIn={login.loggedIn} />
      )}
      <NoticeFooter />
    </>
  );
}
