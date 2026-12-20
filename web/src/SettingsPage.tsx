import { useState } from "react";

import { loggedOut, paths, post } from "./api";
import { Loaded, Prose } from "./components";
import { useInstall } from "./install";
import type { LoginResult, Settings } from "./types";
import { useReport } from "./useReport";

type Leaving = { status: "idle" } | { status: "leaving" } | { status: "error"; message: string };

/** Ends this device's session. The app then shows the login page, in the service's words. */
function LogOut() {
  const [leaving, setLeaving] = useState<Leaving>({ status: "idle" });

  function press() {
    setLeaving({ status: "leaving" });
    post<LoginResult>(paths.logout).then(
      (result) => {
        loggedOut(result.text);
      },
      (error: unknown) => {
        const message = error instanceof Error ? error.message : "Something went wrong.";
        setLeaving({ status: "error", message });
      },
    );
  }

  const busy = leaving.status === "leaving";
  return (
    <>
      <p>
        <button type="button" onClick={press} disabled={busy} aria-busy={busy}>
          {busy ? "Logging out…" : "Log out"}
        </button>
      </p>
      {leaving.status === "error" && (
        <p className="error" role="alert">
          <Prose text={leaving.message} />
        </p>
      )}
    </>
  );
}

function Details({ settings }: { settings: Settings }) {
  return (
    <>
      <dl>
        <dt>Sleeper username</dt>
        <dd>{settings.sleeper_username ?? "Not set"}</dd>
        <dt>Key for The Odds API</dt>
        <dd>{settings.odds_api_key_set ? "Set" : "Not set"}</dd>
        <dt>Version</dt>
        <dd>{settings.version}</dd>
      </dl>
      <p className="soft">
        These are read from the .env file when the service starts. To change one, edit .env
        and start the service again. The key itself is never sent to this page.
      </p>
      <h2>Login</h2>
      <p>
        <Prose text={settings.login} />
      </p>
      {settings.login_required && <LogOut />}
      <h2>Data</h2>
      {settings.credits.map((credit) => (
        <p key={credit} className="soft">
          <Prose text={credit} />
        </p>
      ))}
      <p className="soft">
        The tool reads your leagues and changes nothing in them. Every lineup change and
        waiver claim is yours to make in Sleeper.
      </p>
    </>
  );
}

/** Putting the app on this device's home screen. It needs nothing from the service. */
function InstallSection() {
  const { canInstall, offered, installed, offers, install } = useInstall();
  return (
    <section>
      <h2>Install</h2>
      {installed ? (
        <p>Installed on this device.</p>
      ) : canInstall ? (
        <p>
          <button
            type="button"
            onClick={() => {
              void install();
            }}
          >
            Install on this device
          </button>
        </p>
      ) : (
        <>
          {offers && !offered ? (
            // The button waits for the browser's offer. Say why none has come. After a
            // prompt that was turned down, one did, so only the steps are given.
            <p>
              This browser has not offered to install the app on this page. It does not once
              the app is installed on this device, so look for SportsTools among your apps. If
              it is not there:
            </p>
          ) : (
            <p>To put the app on a home screen:</p>
          )}
          <ul>
            <li>iPhone or iPad: in Safari, tap Share, then Add to Home Screen.</li>
            <li>Android: open the browser&apos;s menu, then tap Install app or Add to Home screen.</li>
            <li>
              A computer: Chrome shows an install icon at the right of the address bar, and an
              install entry in its menu under Cast, save, and share. Edge has one in its menu
              under Apps.
            </li>
          </ul>
          <p className="soft">
            A phone reaches the service over https, with a password set, and installs the app
            from there. The README&apos;s On a phone section has the steps.
          </p>
        </>
      )}
    </section>
  );
}

export function SettingsPage() {
  const { report } = useReport<Settings>(paths.settings);
  return (
    <main>
      <h1>Settings</h1>
      <Loaded report={report} loading="Loading.">
        {(settings) => <Details settings={settings} />}
      </Loaded>
      <InstallSection />
    </main>
  );
}
