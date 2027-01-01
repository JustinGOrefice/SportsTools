import { useEffect, useRef, useState } from "react";

import { ApiError, loggedOut, paths, post } from "./api";
import { Card, Loaded, Prose } from "./components";
import { useInstall } from "./install";
import { type PushState, pushState, sendTest, type TurnedOn, turnOff, turnOn } from "./push";
import type { LoginResult, Notifications, Service, Settings } from "./types";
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

// What the browser says of this device. What is sent, and to how many devices, is the
// service's to say.
export const UNSUPPORTED =
  "This browser cannot get notifications from the app. On an iPhone or iPad, add the app to the home screen and open it from there first.";
export const BLOCKED =
  "Notifications are blocked for the app in this browser. Allow them in the browser's settings for this site, then reload the page.";
export const NOT_ALLOWED = "The browser was not allowed to show notifications, so they are still off.";
export const ON = "Notifications are on for this device.";

type Doing = "on" | "off" | "test";

/**
 * Turning the notifications on and off on this device, and a test. `start` is what the service
 * said of them when it was asked at `readAt`.
 */
function NotificationsSection({ start, readAt }: { start: Notifications; readAt: number }) {
  const [notifications, setNotifications] = useState(start);
  const { key } = notifications;
  // Null until the browser has said where this device stands.
  const [state, setState] = useState<PushState | null>(null);
  const [doing, setDoing] = useState<Doing | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // When a button here last had its answer, or went without one.
  const actedAt = useRef(0);

  // Asked when the page opens, and again when it is read again, as after an answer was lost. A
  // button pressed meanwhile knows better than a page asked for before that was over.
  useEffect(() => {
    if (key === null) return;
    let live = true;
    const holds = () => live && readAt >= actedAt.current;
    pushState(key).then(
      (found) => {
        if (!holds()) return;
        setState(found);
        setNotifications(start);
      },
      () => {
        if (holds()) setState("off");
      },
    );
    return () => {
      live = false;
    };
  }, [key, start, readAt]);

  function act(what: Doing, run: () => Promise<TurnedOn>) {
    setDoing(what);
    setSaid(null);
    setError(null);
    run().then(
      ({ state: next, changed }) => {
        actedAt.current = performance.now();
        setState(next);
        if (changed === null) {
          if (next === "off") setSaid(NOT_ALLOWED);
        } else {
          setSaid(changed.text);
          setNotifications(changed.notifications);
        }
        setDoing(null);
      },
      (failed: unknown) => {
        actedAt.current = performance.now();
        setError(failed instanceof Error ? failed.message : "Something went wrong.");
        // The service does not have this device, so it can be turned on again.
        if (what === "test" && failed instanceof ApiError && failed.status === 409) {
          setState("off");
        }
        setDoing(null);
      },
    );
  }

  const busy = doing !== null;
  return (
    <section className="notifications">
      <h2>Notifications</h2>
      <p>
        <Prose text={notifications.text} />
      </p>
      {key !== null && state === "unsupported" && <p>{UNSUPPORTED}</p>}
      {key !== null && state === "blocked" && <p>{BLOCKED}</p>}
      {key !== null && state === "off" && (
        <div className="buttons">
          <button
            type="button"
            onClick={() => {
              act("on", () => turnOn(key));
            }}
            disabled={busy}
            aria-busy={doing === "on"}
          >
            {doing === "on" ? "Turning on…" : "Turn on notifications on this device"}
          </button>
        </div>
      )}
      {key !== null && state === "on" && (
        <>
          {said === null && error === null && <p>{ON}</p>}
          <div className="buttons">
            <button
              type="button"
              onClick={() => {
                act("test", async () => {
                  const changed = await sendTest();
                  return { state: changed.on ? "on" : "off", changed };
                });
              }}
              disabled={busy}
              aria-busy={doing === "test"}
            >
              {doing === "test" ? "Sending…" : "Send a test"}
            </button>
            <button
              type="button"
              onClick={() => {
                act("off", async () => ({ state: "off", changed: await turnOff() }));
              }}
              disabled={busy}
              aria-busy={doing === "off"}
            >
              {doing === "off" ? "Turning off…" : "Turn off"}
            </button>
          </div>
        </>
      )}
      {said !== null && (
        <p role="status">
          <Prose text={said} />
        </p>
      )}
      {error !== null && (
        <p className="error" role="alert">
          <Prose text={error} />
        </p>
      )}
    </section>
  );
}

/**
 * What each backup and watch beside the service last did, in the service's words. One that
 * needs a look is marked at its edge and in bold.
 */
function ServicesSection({ services }: { services: Service[] }) {
  if (services.length === 0) return null;
  return (
    <section>
      <h2>Backups and watches</h2>
      <ul className="cards">
        {services.map(({ name, text, flagged }) => (
          <Card key={name} label={name} tone={flagged ? "alert" : undefined} reasons={[]}>
            <span className="message">
              {flagged ? (
                <strong>
                  <Prose text={text} />
                </strong>
              ) : (
                <Prose text={text} />
              )}
            </span>
          </Card>
        ))}
      </ul>
    </section>
  );
}

function Details({ settings, readAt }: { settings: Settings; readAt: number }) {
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
      <ServicesSection services={settings.services} />
      <h2>Login</h2>
      <p>
        <Prose text={settings.login} />
      </p>
      {settings.login_required && <LogOut />}
      <NotificationsSection start={settings.notifications} readAt={readAt} />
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
            from there. The Web App guide&apos;s On a phone section has the steps.
          </p>
        </>
      )}
    </section>
  );
}

export function SettingsPage() {
  const { report, readAt } = useReport<Settings>(paths.settings, undefined, { forms: true });
  return (
    <main>
      <h1>Settings</h1>
      <Loaded report={report} loading="Loading.">
        {(settings) => <Details settings={settings} readAt={readAt ?? 0} />}
      </Loaded>
      <InstallSection />
    </main>
  );
}
