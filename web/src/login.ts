import { useCallback, useEffect, useState } from "react";

import { LOGGED_OUT } from "./api";

// Whether the app shows the login page. The service asks for a password only when it
// listens beyond the computer it runs on. Then any request from a device without a
// session is refused, and `api.ts` says so with an event, which this hook hears.

export interface Login {
  /** What the login page says, in the service's words. Null while the pages are shown. */
  out: string | null;
  /** Counts the logins, so the pages can start afresh once logged in. */
  logins: number;
  /** Show the pages again, once the service has taken the password. */
  loggedIn: () => void;
}

export function useLogin(): Login {
  const [out, setOut] = useState<string | null>(null);
  const [logins, setLogins] = useState(0);

  useEffect(() => {
    const heard = (event: Event) => {
      setOut(event instanceof CustomEvent && typeof event.detail === "string" ? event.detail : "");
    };
    window.addEventListener(LOGGED_OUT, heard);
    return () => {
      window.removeEventListener(LOGGED_OUT, heard);
    };
  }, []);

  const loggedIn = useCallback(() => {
    setOut(null);
    setLogins((count) => count + 1);
  }, []);

  return { out, logins, loggedIn };
}
